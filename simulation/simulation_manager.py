"""
SimulationManager (H-14): owns every component and the simulation lifecycle.

Threads it starts (TRD 2.4 - no thread per vehicle):
    Generator-N / -S / -E / -W   producers, one per lane
    SignalController             scheduling + phase supervision
    Approach-N / -S / -E / -W    consumers: request the intersection, release vehicles
    EmergencyMonitor             emergency detection

The GUI runs on the main thread and only reads immutable snapshots produced
by ``snapshot()``; it never touches worker state directly.
"""

import queue
import random
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from config import (ALGORITHMS, ARRIVAL_SCALE, ARRIVAL_SCALE_MAX, ARRIVAL_SCALE_MIN,
                    BASE_ARRIVAL_RATES, CROSS_TIME, DEFAULT_ALGORITHM, DEFAULT_SPEED,
                    DIRECTIONS, EMERGENCY_TYPES, LANE_CAPACITY, MOVEMENT_MAX_CLAIMS,
                    RESOURCE_NAMES, RESOURCE_TOTALS, VEHICLE_TYPES)
from analytics.metrics import MetricsCalculator
from emergency.emergency_manager import EmergencyManager
from models.traffic_lane import TrafficLane
from scheduling.fcfs import FCFSScheduler
from scheduling.priority import PriorityScheduler
from scheduling.round_robin import RoundRobinScheduler
from scheduling.sjf import SJFScheduler
from simulation.intersection_manager import IntersectionManager
from simulation.signal_controller import SignalController
from simulation.vehicle_generator import VehicleGenerator
from synchronization.bankers_algorithm import BankersAlgorithm
from synchronization.mutex_manager import MutexManager
from utils.helpers import IdGenerator, SimulationClock
from utils.logger import EventLogger

EXIT_ANIMATION_TIME = 1.6   # sim seconds a completed vehicle keeps driving away on screen


class SimState(str, Enum):
    STOPPED = "STOPPED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"


# ----------------------------------------------------------------------
# Immutable snapshot passed to the GUI
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class VehicleView:
    vehicle_id: int
    direction: str
    vehicle_type: str
    is_emergency: bool
    stage: str          # "waiting" | "crossing" | "exiting"
    progress: float     # 0..1 within crossing / exiting
    turn: str = "straight"


@dataclass(frozen=True)
class SimulationSnapshot:
    state: str
    algorithm: str
    sim_time: float
    speed: float
    arrival_scale: float
    queues: dict
    moving: tuple
    signals: dict
    phase: str
    active_direction: Optional[str]
    active_directions: tuple
    phase_remaining: Optional[float]
    phase_reason: str
    intersection: dict
    mutex: dict
    lane_free_slots: dict
    lane_capacity: int
    blocked_producers: dict
    total_generated: int
    total_completed: int
    waiting_count: int
    emergency_pending: tuple
    emergency_direction: Optional[str]
    emergencies_detected: int
    preemptions: int
    decisions: int
    metrics: Optional[dict]
    threads: tuple
    logs: tuple = field(default_factory=tuple)


class SimulationManager:
    def __init__(self, speed: float = DEFAULT_SPEED, seed: Optional[int] = None,
                 algorithm: str = DEFAULT_ALGORITHM, arrival_scale: float = ARRIVAL_SCALE,
                 echo_logs: bool = False):
        self._lifecycle_lock = threading.RLock()
        self._config_lock = threading.Lock()
        self._speed = speed
        self._seed = seed
        self._echo = echo_logs
        self._algorithm = algorithm
        self._arrival_scale = arrival_scale
        self._metrics_cache = (None, -1.0)   # (result, real time computed)
        self._build()

    # ==================================================================
    # Construction
    # ==================================================================
    def _build(self) -> None:
        self.state = SimState.STOPPED
        self.clock = SimulationClock(self._speed)
        self.logger = EventLogger(self.clock, echo=self._echo)
        self.mutexes = MutexManager(self.logger)
        self.stop_event = threading.Event()
        self.emergency_channel: queue.Queue = queue.Queue()
        self._ids = IdGenerator()
        rng = random.Random(self._seed)

        self.lanes = {d: TrafficLane(d, LANE_CAPACITY, self.emergency_channel) for d in DIRECTIONS}

        bankers = BankersAlgorithm(RESOURCE_NAMES, RESOURCE_TOTALS, MOVEMENT_MAX_CLAIMS)
        self.intersection = IntersectionManager(self.clock, self.logger, self.mutexes,
                                                resource_gate=bankers)

        self.schedulers = {
            "FCFS": FCFSScheduler(),
            "SJF": SJFScheduler(),
            "RR": RoundRobinScheduler(),
            "PRIORITY": PriorityScheduler(),
        }

        self._stats_lock = threading.Lock()
        self._completed: list = []
        self._recent_exits: deque = deque(maxlen=64)

        self.controller = SignalController(self.lanes, self.intersection, self.clock, self.logger,
                                           self.stop_event, self._current_scheduler,
                                           self._on_vehicle_completed)
        self.generators = {
            d: VehicleGenerator(self.lanes[d], self.clock, self.logger, self._ids,
                                self._arrival_rate, self.stop_event,
                                random.Random(rng.random()))
            for d in DIRECTIONS
        }
        self.emergency_monitor = EmergencyManager(self.emergency_channel, self.controller,
                                                  self.logger, self.stop_event)
        self._threads = [*self.generators.values(), *self.controller.workers.values(),
                         self.controller, self.emergency_monitor]
        self._metrics_cache = (None, -1.0)

    # ==================================================================
    # Lifecycle (FR-19)
    # ==================================================================
    def start(self) -> None:
        with self._lifecycle_lock:
            if self.state == SimState.STOPPED and self.stop_event.is_set():
                # Threads cannot be restarted once stopped: start a fresh run.
                self._build()
            if self.state == SimState.STOPPED:
                for t in self._threads:
                    t.start()
                self.clock.resume()
                self.state = SimState.RUNNING
                self.logger.log("SYSTEM", f"Simulation started ({len(self._threads)} worker "
                                          f"threads, algorithm {self.algorithm})")
            elif self.state == SimState.PAUSED:
                self.resume()

    def pause(self) -> None:
        with self._lifecycle_lock:
            if self.state == SimState.RUNNING:
                self.clock.pause()
                self.state = SimState.PAUSED
                self.logger.log("SYSTEM", "Simulation paused")

    def resume(self) -> None:
        with self._lifecycle_lock:
            if self.state == SimState.PAUSED:
                self.clock.resume()
                self.state = SimState.RUNNING
                self.logger.log("SYSTEM", "Simulation resumed")

    def toggle_pause(self) -> None:
        with self._lifecycle_lock:
            if self.state == SimState.RUNNING:
                self.pause()
            else:
                self.start()

    def stop(self, timeout: float = 2.0) -> None:
        with self._lifecycle_lock:
            self.stop_event.set()
            self.clock.resume()          # let paused waiters observe the stop
            deadline = time.monotonic() + timeout
            for t in self._threads:
                if t.is_alive():
                    t.join(max(0.0, deadline - time.monotonic()))
            self.clock.pause()
            self.state = SimState.STOPPED

    def reset(self) -> None:
        with self._lifecycle_lock:
            self.stop()
            self._build()
            self.logger.log("SYSTEM", "Simulation reset - all queues, signals and statistics cleared")

    # ==================================================================
    # Runtime controls (FR-20)
    # ==================================================================
    @property
    def algorithm(self) -> str:
        with self._config_lock:
            return self._algorithm

    def set_algorithm(self, name: str) -> None:
        if name not in ALGORITHMS:
            raise ValueError(f"Unknown algorithm {name}")
        with self._config_lock:
            if name == self._algorithm:
                return
            self._algorithm = name
        self.logger.log("SCHED", f"Algorithm switched to {name} (applies from next decision)")

    def _current_scheduler(self):
        with self._config_lock:
            name = self._algorithm
        return name, self.schedulers[name]

    @property
    def arrival_scale(self) -> float:
        with self._config_lock:
            return self._arrival_scale

    def adjust_traffic(self, delta: float) -> None:
        with self._config_lock:
            self._arrival_scale = round(min(ARRIVAL_SCALE_MAX,
                                            max(ARRIVAL_SCALE_MIN, self._arrival_scale + delta)), 2)
            value = self._arrival_scale
        self.logger.log("SYSTEM", f"Traffic intensity set to x{value:.2f}")

    def _arrival_rate(self, direction: str) -> float:
        return BASE_ARRIVAL_RATES[direction] * self.arrival_scale

    def set_speed(self, speed: float) -> None:
        self._speed = speed
        self.clock.set_speed(speed)

    def spawn_vehicle(self, direction: str, vehicle_type: str = "ambulance") -> None:
        if vehicle_type not in VEHICLE_TYPES:
            raise ValueError(vehicle_type)
        self.generators[direction].inject(vehicle_type)
        if vehicle_type in EMERGENCY_TYPES:
            self.logger.log("SYSTEM", f"User requested {vehicle_type.replace('_', ' ')} on {direction}")

    # ==================================================================
    # Statistics
    # ==================================================================
    def _on_vehicle_completed(self, vehicle) -> None:
        with self._stats_lock:
            self._completed.append(vehicle)
            self._recent_exits.append(vehicle)

    def completed_vehicles(self) -> list:
        with self._stats_lock:
            return list(self._completed)

    def compute_metrics(self) -> dict:
        return MetricsCalculator().compute(self.completed_vehicles(), self.clock.now(),
                                           self.intersection.busy_time())

    def _metrics(self) -> Optional[dict]:
        """MetricsCalculator result; cached so it runs at most twice a second."""
        result, computed_at = self._metrics_cache
        if time.monotonic() - computed_at < 0.5:
            return result
        result = self.compute_metrics()
        self._metrics_cache = (result, time.monotonic())
        return result

    # ==================================================================
    # Snapshot for the GUI (immutable)
    # ==================================================================
    def snapshot(self, log_lines: int = 14) -> SimulationSnapshot:
        now = self.clock.now()
        ctrl = self.controller.snapshot()

        queues = {}
        for d, lane in self.lanes.items():
            queues[d] = tuple(VehicleView(v.vehicle_id, d, v.vehicle_type, v.is_emergency,
                                          "waiting", 0.0, v.turn) for v in lane.snapshot())

        moving = [VehicleView(v.vehicle_id, v.direction, v.vehicle_type, v.is_emergency,
                              "crossing", min(1.0, max(0.0, (now - v.start_time) / CROSS_TIME)), v.turn)
                  for v in ctrl["crossing"]]
        with self._stats_lock:
            exits = list(self._recent_exits)
            completed = len(self._completed)
        for v in exits:
            age = now - v.completion_time
            if 0 <= age < EXIT_ANIMATION_TIME:
                moving.append(VehicleView(v.vehicle_id, v.direction, v.vehicle_type,
                                          v.is_emergency, "exiting", age / EXIT_ANIMATION_TIME, v.turn))

        generated = sum(g.generated for g in self.generators.values())
        waiting = sum(len(q) for q in queues.values())
        ends = ctrl["phase_ends_at"]

        return SimulationSnapshot(
            state=self.state.value,
            algorithm=self.algorithm,
            sim_time=now,
            speed=self.clock.speed,
            arrival_scale=self.arrival_scale,
            queues=queues,
            moving=tuple(moving),
            signals=ctrl["signals"],
            phase=ctrl["phase"],
            active_direction=ctrl["active_direction"],
            active_directions=ctrl["active_directions"],
            phase_remaining=max(0.0, ends - now) if ends is not None else None,
            phase_reason=ctrl["phase_reason"],
            intersection=self.intersection.snapshot(),
            mutex=self.intersection.mutex.stats(),
            lane_free_slots={d: lane.slots.available for d, lane in self.lanes.items()},
            lane_capacity=LANE_CAPACITY,
            blocked_producers={d: g.blocked for d, g in self.generators.items()},
            total_generated=generated,
            total_completed=completed,
            waiting_count=waiting,
            emergency_pending=ctrl["pending_emergencies"],
            emergency_direction=ctrl["emergency_direction"],
            emergencies_detected=self.emergency_monitor.detected,
            preemptions=ctrl["preemptions"],
            decisions=ctrl["decisions"],
            metrics=self._metrics(),
            threads=tuple((t.name, t.is_alive()) for t in self._threads),
            logs=self.logger.recent(log_lines),
        )

    def summary(self) -> dict:
        snap = self.snapshot()
        return {
            "sim_time": round(snap.sim_time, 1),
            "algorithm": snap.algorithm,
            "generated": snap.total_generated,
            "completed": snap.total_completed,
            "waiting": snap.waiting_count,
            "queues": {d: len(q) for d, q in snap.queues.items()},
            "preemptions": snap.preemptions,
            "conflicts_prevented": snap.intersection["conflicts_prevented"],
            "safety_violations": snap.intersection["violations"],
            "right_turns_delayed": snap.intersection["turns_delayed"],
            "bankers_denied": snap.intersection["bankers"]["denied"],
            "mutex_acquisitions": snap.mutex["acquisitions"],
            "mutex_contentions": snap.mutex["contentions"],
            "blocked_producers": snap.blocked_producers,
            "metrics": snap.metrics,
        }
