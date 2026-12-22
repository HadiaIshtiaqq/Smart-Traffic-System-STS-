"""
SignalController (H-10) and ApproachWorker: signal phases and vehicle release.

Threads:

* ``SignalController`` plans and supervises each phase. A phase serves the
  lane the scheduler picks plus, when it has traffic, the opposite lane:
  opposite approaches (N+S, E+W) do not cross, so they share the green.
* ``Approach-N/S/E/W``: one worker per approach. When its phase starts, the
  worker requests the intersection for its own movement (Banker's gate,
  counting semaphore, mutex + conflict guard). It releases vehicles while
  green, shows yellow, waits until its own vehicles have left the box, and
  releases its access. In a paired phase two workers do this at the same
  time, so they really compete for the semaphore, the mutex and the zones.

Each cycle the controller:
  1. serves any pending emergency first (preemption, TRD 2.8);
  2. builds LaneRequests for non-empty lanes and asks the selected scheduler
     which lane to serve;
  3. computes the green time (dynamic formula, or the scheduler's quantum);
  4. runs a safe phase: workers GREEN -> YELLOW -> box clear -> release,
     then ALL-RED before the next phase.

A green ends early when its lane empties (gap-out), and is cut short safely
if an emergency arrives on an approach that is not being served.

Right turns cross the oncoming lane. When a right-turning vehicle reaches the
stop line, its worker requests the extra zone through Banker's Algorithm. If
oncoming traffic is using it, the vehicle waits and turns once the oncoming
approach has finished, even if its own green time ran out meanwhile. If the
oncoming lane has a right turn too, one side is refused and goes next time.

If a
scheduler raises any error, the controller logs it and uses a fallback
rotation, so a scheduler bug never stops the simulation.
"""

import threading
from typing import Optional

from config import (ALL_RED_TIME, CONFLICTS, CROSS_TIME, DIRECTIONS, EMERGENCY_MAX_GREEN,
                    G_MAX, G_MIN, TS, TV, YELLOW_TIME)
from models.lane_request import LaneRequest
from models.traffic_signal import SignalState, TrafficSignal


def compute_green_time(n_vehicles: int, tv: float = TV, ts: float = TS,
                       g_min: float = G_MIN, g_max: float = G_MAX) -> float:
    """FR-09:  G = min(Gmax, max(Gmin, N * Tv + Ts))."""
    return min(g_max, max(g_min, n_vehicles * tv + ts))


# Phase names shown on the dashboard
IDLE, GREEN, YELLOW, ALL_RED = "IDLE", "GREEN", "YELLOW", "ALL-RED"

# The approach that can share a green with each direction (does not cross it).
OPPOSITE = {d: next(o for o in DIRECTIONS if o != d and o not in CONFLICTS[d])
            for d in DIRECTIONS}


class ApproachWorker(threading.Thread):
    """Serves one approach during the phases the controller gives it."""

    def __init__(self, direction: str, controller: "SignalController"):
        super().__init__(name=f"Approach-{direction}", daemon=True)
        self.direction = direction
        self._ctl = controller
        self._lock = threading.Lock()          # protects the phase parameters below
        self._green_time = 0.0
        self._green_until = 0.0
        self._emergency = False
        self._go = threading.Event()
        self._idle = threading.Event()
        self._idle.set()
        self._end_green = threading.Event()
        self.granted = False

    # -- called by the controller ----------------------------------------
    def begin(self, green_time: float, emergency: bool) -> None:
        with self._lock:
            self._green_time = green_time
            self._green_until = float("inf")   # set when access is granted
            self._emergency = emergency
        self.granted = False
        self._end_green.clear()
        self._idle.clear()
        self._go.set()

    @property
    def busy(self) -> bool:
        return not self._idle.is_set()

    def end_green(self) -> None:
        self._end_green.set()

    def extend_for_emergency(self, now: float) -> None:
        with self._lock:
            self._emergency = True
            self._green_until = max(self._green_until, now + EMERGENCY_MAX_GREEN)

    # -- worker loop -----------------------------------------------------
    def run(self) -> None:
        stop = self._ctl._stop_event
        while not stop.is_set():
            if not self._go.wait(0.05):
                continue
            self._go.clear()
            try:
                self._serve()
            except Exception as exc:              # never let one phase kill the worker
                self._ctl._logger.log("SIGNAL", f"{self.name} error {exc!r} - phase ended")
            finally:
                self._idle.set()

    def _serve(self) -> None:
        ctl, d = self._ctl, self.direction
        clock, stop = ctl._clock, ctl._stop_event
        if not ctl.request_green(d, owner=self.name):
            return
        self.granted = True
        lane = ctl.lanes[d]
        try:
            start = clock.now()
            with self._lock:
                self._green_until = start + self._green_time
                until = self._green_until
            ctl._set_signal(d, SignalState.GREEN, until)
            shown_until = until
            next_release = start
            turn_zone = False                     # holds the extra right-turn zone
            turn_waiting = False
            while not stop.is_set() and not self._end_green.is_set():
                if not clock.running:
                    stop.wait(0.05)
                    continue
                now = clock.now()
                ctl._complete_crossed(now)
                with self._lock:
                    until, emergency = self._green_until, self._emergency
                if until != shown_until:          # green extended for an emergency
                    ctl._set_signal(d, SignalState.GREEN, until)
                    shown_until = until
                if emergency and not lane.has_emergency():
                    break                         # emergency vehicle has entered the box
                if now >= until and not turn_waiting:
                    break
                if now >= next_release:
                    head = lane.peek()
                    if head is None:
                        break                     # gap-out: lane is empty
                    if head.turn == "right" and not turn_zone:
                        answer = ctl.intersection.request_turn(d, self.name)
                        if answer == "refused":
                            break
                        turn_zone = answer == "granted"
                        turn_waiting = not turn_zone
                        if turn_waiting:
                            stop.wait(0.02)
                            continue
                        now = clock.now()
                    # Release on schedule (one vehicle per TV) so timing does
                    # not drift with the polling interval.
                    t = next_release if next_release >= now - TV else now
                    vehicle = lane.dequeue(t)
                    vehicle.mark_crossing(t)
                    ctl.intersection.vehicle_enter(vehicle, self.name)
                    ctl._add_crossing(vehicle)
                    next_release = t + TV
                stop.wait(clock.wait_hint(min(until, next_release)))

            # Green -> Yellow, then wait until this approach's vehicles are out.
            now = clock.now()
            ctl._set_signal(d, SignalState.YELLOW, now + YELLOW_TIME)
            ctl._tick(now + YELLOW_TIME)
            while not stop.is_set() and not ctl.intersection.is_clear(d):
                ctl._tick(clock.now() + 0.05)
        finally:
            ctl._set_signal(d, SignalState.RED, None)
            ctl.release_intersection(d, owner=self.name)


class SignalController(threading.Thread):
    def __init__(self, lanes: dict, intersection, clock, logger, stop_event: threading.Event,
                 scheduler_provider, on_vehicle_completed):
        super().__init__(name="SignalController", daemon=True)
        self.lanes = lanes
        self.intersection = intersection
        self._clock = clock
        self._logger = logger
        self._stop_event = stop_event
        self._scheduler_provider = scheduler_provider
        self._on_completed = on_vehicle_completed

        self._state_lock = threading.Lock()   # protects everything below
        self.signals = {d: TrafficSignal(d) for d in DIRECTIONS}
        self._signal_ends: dict[str, Optional[float]] = {d: None for d in DIRECTIONS}
        self._phase_dirs: tuple = ()
        self._all_red_until: Optional[float] = None
        self.phase_reason = ""
        self._crossing: list = []
        self._pending_emergencies: dict[str, float] = {}   # direction -> request time
        self.emergency_direction: Optional[str] = None
        self.preemptions = 0
        self.decisions = 0

        self.workers = {d: ApproachWorker(d, self) for d in DIRECTIONS}

        self._fallback_order = ("N", "E", "S", "W")
        self._fallback_last: Optional[str] = None
        self._last_phase: tuple = ()
        self._errors_logged: set = set()

    # ==================================================================
    # Integration contract (TRD 5.4)
    # ==================================================================
    def request_green(self, direction: str, owner: Optional[str] = None) -> bool:
        """Validate phase, conflicts and resource availability, then occupy."""
        return self.intersection.request_access(direction, owner=owner or self.name,
                                                stop_event=self._stop_event,
                                                right_turns=self.lanes[direction].has_right_turn())

    def release_intersection(self, direction: str, owner: Optional[str] = None) -> None:
        self.intersection.release(direction, owner=owner or self.name)

    def request_preemption(self, direction: str, vehicle=None) -> None:
        """Called by the EmergencyManager thread when an emergency vehicle is detected."""
        with self._state_lock:
            if direction not in self._pending_emergencies:
                self._pending_emergencies[direction] = self._clock.now()

    # ==================================================================
    # Worker loop
    # ==================================================================
    def run(self) -> None:
        while not self._stop_event.is_set():
            if not self._clock.running:
                self._stop_event.wait(0.05)
                continue
            try:
                self._cycle()
            except Exception as exc:
                # Keep the intersection running whatever went wrong in one cycle.
                self._logger.log("SIGNAL", f"Controller error {exc!r} - recovering")
                for w in self.workers.values():
                    w.end_green()
                self._wait_for_workers()
                self._tick(self._clock.now() + 0.2)

        # Shutting down: show all red.
        with self._state_lock:
            self._phase_dirs = ()
            self._all_red_until = None
            self.phase_reason = "stopped"

    def _cycle(self) -> None:
        emergency_dir = self._next_emergency()
        if emergency_dir is not None:
            self._serve_emergency(emergency_dir)
            return

        requests = self._build_requests()
        if not requests:
            with self._state_lock:
                self.phase_reason = "no traffic"
            self._tick(self._clock.now() + 0.1)
            return

        direction, green_time, reason = self._select(requests)
        dirs = [direction]
        partner = OPPOSITE[direction]
        if any(r.direction == partner for r in requests):
            dirs.append(partner)
        self._run_phase(tuple(dirs), green_time, reason)

    # ------------------------------------------------------------------
    # Scheduling
    # ------------------------------------------------------------------
    def _build_requests(self) -> list:
        now = self._clock.now()
        requests = []
        for d in DIRECTIONS:
            lane = self.lanes[d]
            n = len(lane)
            oldest = lane.oldest_arrival()
            if n == 0 or oldest is None:
                continue
            requests.append(LaneRequest(
                direction=d,
                queue_length=n,
                oldest_arrival=oldest,
                estimated_clear_time=n * TV,
                max_priority=lane.max_priority(),
                has_emergency=lane.has_emergency(),
                last_served=lane.last_served,
                request_time=now,
            ))
        return requests

    def _select(self, requests: list):
        name, scheduler = self._scheduler_provider()
        by_dir = {r.direction: r for r in requests}
        chosen = None
        policy = name
        try:
            result = scheduler.schedule(list(requests))
            chosen = result.direction if isinstance(result, LaneRequest) else result
            if not isinstance(chosen, str) or chosen not in by_dir:
                self._logger.log("SCHED", f"{name} returned invalid lane {result!r}; using fallback")
                chosen = None
        except NotImplementedError:
            self._log_once((name, "missing"), f"{name} not implemented yet - using fallback rotation")
        except Exception as exc:
            self._log_once((name, type(exc).__name__),
                           f"{name} raised {exc!r} - using fallback rotation")
        if chosen is None:
            chosen = self._fallback(by_dir)
            policy = f"{name}*fallback"

        quantum = getattr(scheduler, "time_quantum", None)
        n = by_dir[chosen].queue_length
        try:
            green = float(quantum) if quantum else compute_green_time(n)
        except (TypeError, ValueError):
            green = compute_green_time(n)
        with self._state_lock:
            self.decisions += 1
        queues = " ".join(f"{d}={by_dir[d].queue_length if d in by_dir else 0}" for d in DIRECTIONS)
        self._logger.log("SCHED", f"[{policy}] selected {chosen} (queues {queues}) green={green:.1f}s")
        return chosen, green, policy

    def _log_once(self, key, message: str) -> None:
        if key not in self._errors_logged:
            self._errors_logged.add(key)
            self._logger.log("SCHED", message)

    def _fallback(self, by_dir: dict) -> str:
        """Rotation used when a scheduler is missing or fails. Skips the lanes just served."""
        order = self._fallback_order
        start = (order.index(self._fallback_last) + 1) if self._fallback_last in order else 0
        rotation = [order[(start + i) % len(order)] for i in range(len(order))]
        candidates = [d for d in rotation if d in by_dir]
        fresh = [d for d in candidates if d not in self._last_phase]
        chosen = (fresh or candidates or list(by_dir))[0]
        self._fallback_last = chosen
        return chosen

    # ------------------------------------------------------------------
    # Emergency preemption
    # ------------------------------------------------------------------
    def _next_emergency(self) -> Optional[str]:
        """Earliest pending emergency whose vehicle is still waiting."""
        with self._state_lock:
            pending = dict(self._pending_emergencies)
        for d in list(pending):
            if not self.lanes[d].has_emergency():
                with self._state_lock:
                    self._pending_emergencies.pop(d, None)
                del pending[d]
        if not pending:
            return None
        return min(pending, key=lambda d: self.lanes[d].earliest_emergency_arrival() or pending[d])

    def _other_emergency_pending(self, served: tuple) -> Optional[str]:
        with self._state_lock:
            for d in self._pending_emergencies:
                if d not in served:
                    return d
        return None

    def _own_emergency_pending(self, direction: str) -> bool:
        with self._state_lock:
            return direction in self._pending_emergencies

    def _serve_emergency(self, direction: str) -> None:
        with self._state_lock:
            self.preemptions += 1
            self.emergency_direction = direction
        self._logger.log("EMERGENCY", f"Preemption: granting emergency corridor to {direction}")
        self._run_phase((direction,), EMERGENCY_MAX_GREEN, "EMERGENCY", emergency=True)
        with self._state_lock:
            if not self.lanes[direction].has_emergency():
                self._pending_emergencies.pop(direction, None)
            self.emergency_direction = None
        self._logger.log("EMERGENCY", f"Emergency vehicle cleared {direction}; resuming normal scheduling")

    # ------------------------------------------------------------------
    # One safe signal phase
    # ------------------------------------------------------------------
    def _run_phase(self, dirs: tuple, green_time: float, reason: str,
                   emergency: bool = False) -> None:
        with self._state_lock:
            self._phase_dirs = dirs
            self.phase_reason = reason
        self._last_phase = dirs
        for d in dirs:
            self.workers[d].begin(green_time, emergency)
            # The scheduler's pick asks first; if both lanes cannot be safe
            # together (two right turns), it is the partner that is delayed.
            while (self.workers[d].busy and not self.workers[d].granted
                   and not self._stop_event.wait(0.002)):
                pass

        preempted = False
        while not self._stop_event.is_set() and any(self.workers[d].busy for d in dirs):
            if not self._clock.running:
                self._stop_event.wait(0.05)
                continue
            now = self._clock.now()
            self._complete_crossed(now)
            if not emergency:
                other = self._other_emergency_pending(dirs)
                if other is not None and not preempted:
                    preempted = True
                    self._logger.log("EMERGENCY", f"Emergency on {other}: ending {'+'.join(dirs)} "
                                                  f"green early (safe preemption)")
                    for d in dirs:
                        self.workers[d].end_green()
                for d in dirs:
                    if not preempted and self._own_emergency_pending(d) and self.workers[d].busy:
                        # Emergency is behind the current green: keep serving it.
                        emergency = True
                        self.workers[d].extend_for_emergency(now)
                        if self.lanes[d].has_right_turn():
                            # A right turn may block the way until oncoming traffic stops.
                            for other in dirs:
                                if other != d:
                                    self.workers[other].end_green()
                        with self._state_lock:
                            self.emergency_direction = d
                            self.phase_reason = "EMERGENCY"
                        self._logger.log("EMERGENCY", f"Emergency in active green {d}: extending green")
                        break
            self._stop_event.wait(0.02)
        self._wait_for_workers()

        granted = any(self.workers[d].granted for d in dirs)
        with self._state_lock:
            if emergency:
                self.emergency_direction = None
        if not granted:
            with self._state_lock:
                self._phase_dirs = ()
            self._tick(self._clock.now() + 0.2)   # access denied - retry later
            return

        # All-red clearance before the next phase.
        now = self._clock.now()
        with self._state_lock:
            self._all_red_until = now + ALL_RED_TIME
        self._logger.log("SIGNAL", f"ALL-RED clearance ({ALL_RED_TIME:.1f}s)")
        self._tick(now + ALL_RED_TIME)
        with self._state_lock:
            self._all_red_until = None
            self._phase_dirs = ()
            self.phase_reason = ""

    def _wait_for_workers(self) -> None:
        while not self._stop_event.is_set() and any(w.busy for w in self.workers.values()):
            self._complete_crossed(self._clock.now())
            self._stop_event.wait(0.02)

    # ------------------------------------------------------------------
    # Helpers (called from the controller and the approach workers)
    # ------------------------------------------------------------------
    def _tick(self, until: float) -> None:
        """Wait (in sim time) until ``until`` while finishing crossings."""
        while not self._stop_event.is_set() and self._clock.now() < until:
            self._complete_crossed(self._clock.now())
            self._stop_event.wait(self._clock.wait_hint(until))

    def _add_crossing(self, vehicle) -> None:
        with self._state_lock:
            self._crossing.append(vehicle)

    def _complete_crossed(self, now: float) -> None:
        with self._state_lock:
            done = [v for v in self._crossing if now - v.start_time >= CROSS_TIME]
            for v in done:
                self._crossing.remove(v)
        for v in done:
            # Exact completion time, independent of how often this is polled.
            v.mark_completed(v.start_time + CROSS_TIME)
            self.intersection.vehicle_exit(v, threading.current_thread().name)
            self._on_completed(v)

    def _set_signal(self, direction: str, state: SignalState, ends_at: Optional[float]) -> None:
        now = self._clock.now()
        with self._state_lock:
            sig = self.signals[direction]
            changed = sig.state != state
            if changed:
                sig.set(state, now)
            self._signal_ends[direction] = ends_at
        if changed and state in (SignalState.GREEN, SignalState.YELLOW):
            extra = f" ({ends_at - now:.1f}s)" if ends_at is not None else ""
            self._logger.log("SIGNAL", f"{direction} {state.value}{extra}")

    def snapshot(self) -> dict:
        with self._state_lock:
            greens = [d for d in DIRECTIONS if self.signals[d].state == SignalState.GREEN]
            yellows = [d for d in DIRECTIONS if self.signals[d].state == SignalState.YELLOW]
            if greens:
                phase, active = GREEN, greens + yellows
            elif yellows:
                phase, active = YELLOW, yellows
            elif self._all_red_until is not None:
                phase, active = ALL_RED, list(self._phase_dirs)
            else:
                phase, active = IDLE, []
            # List the scheduler's pick first.
            active.sort(key=lambda d: (self._phase_dirs.index(d) if d in self._phase_dirs else 9))
            if phase == ALL_RED:
                ends = self._all_red_until
            else:
                ends_list = [self._signal_ends[d] for d in active if self._signal_ends[d] is not None]
                ends = max(ends_list) if ends_list else None
            return {
                "signals": {d: s.state.value for d, s in self.signals.items()},
                "phase": phase,
                "active_direction": active[0] if active else None,
                "active_directions": tuple(active),
                "phase_ends_at": ends,
                "phase_reason": self.phase_reason,
                "crossing": tuple(self._crossing),
                "pending_emergencies": tuple(self._pending_emergencies),
                "emergency_direction": self.emergency_direction,
                "preemptions": self.preemptions,
                "decisions": self.decisions,
            }
