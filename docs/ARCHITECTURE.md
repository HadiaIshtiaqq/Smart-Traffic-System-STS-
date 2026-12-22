# STMS Architecture and Concurrency

Author: Hadia Ishtiaq (tasks H-01 to H-14).

This document explains how STMS runs its threads and keeps them in sync. It is written for the project report and for viva preparation.

## 1. Components

```
                    USER (mouse / keyboard)
                              |
            TrafficDashboard  (main thread, Pygame loop)
                 |  reads immutable SimulationSnapshot
                 |  calls manager methods (start, pause, set_algorithm, ...)
                 v
                     SimulationManager
   ┌──────────────┬──────────────┼──────────────────┬──────────────────┐
Generator-N/S/E/W  TrafficLane x4  SignalController   EmergencyMonitor
 (producers)       (bounded        (scheduling +      (detects
                    buffers)        phase control)     emergencies)
                                      |   calls Scheduler.schedule()
                                      v   starts a phase on 1 or 2 workers
                               Approach-N/S/E/W  (consumers)
                                      |   each requests the intersection itself
                                      v
                             IntersectionManager
                     ┌───────────────┼─────────────────┐
              Banker's gate     Counting semaphore   Mutex + conflict guard
                                "intersection" (1)   (occupancy state)
```

## 2. Threads

There is no thread per vehicle. Vehicles are data objects held in lane queues.

| Thread | Role | Blocks on |
|---|---|---|
| Main thread | Pygame events, rendering | `clock.tick(60)` |
| `Generator-N/S/E/W` | Poisson arrivals into its own lane (producer) | lane slot semaphore when the lane is full |
| `SignalController` | Builds lane requests, asks the scheduler, starts each phase on one or two approach workers, handles preemption, runs all-red | sim-time waits |
| `Approach-N/S/E/W` | Requests the intersection for its movement, releases vehicles while green, shows yellow, releases access once its vehicles are out (consumer) | Banker's gate, intersection semaphore, mutex |
| `EmergencyMonitor` | Detects emergency vehicles, requests preemption | `queue.Queue.get()` on the emergency channel |

All workers are stopped by one `threading.Event` (`stop_event`). Every wait uses a timeout and checks that event, so shutdown and reset finish in under 0.1 seconds.

Pause works through `SimulationClock`. Simulated time freezes while paused, and every worker measures time with this clock, so arrivals, green timers and vehicle movement all stop together.

## 3. Synchronization

| Shared resource | Mechanism | File |
|---|---|---|
| Intersection occupancy (who holds the zone, which vehicles are inside) | `Mutex` (threading.Lock), with the owner, acquisition and contention counts logged | `synchronization/mutex_manager.py` |
| Central conflict zone | `CountingSemaphore("intersection", 2)` | `synchronization/semaphore_manager.py` |
| Quadrant zones (deadlock avoidance) | `BankersAlgorithm` | `synchronization/bankers_algorithm.py` |
| Lane capacity | `CountingSemaphore("lane-X", 9)` per lane, as a bounded buffer | `models/traffic_lane.py` |
| Lane deque | Internal lock | `models/traffic_lane.py` |
| Emergency notifications | `queue.Queue`, which is thread-safe | `emergency/emergency_manager.py` |
| GUI data | Immutable `SimulationSnapshot` dataclasses | `simulation/simulation_manager.py` |

A mutex protects **state**: only one thread may change the occupancy table at a time. A semaphore counts **resources**: the number of free movement slots or lane spaces. They are not interchangeable, so STMS uses both.

### Bounded buffer (producer/consumer)

```
Generator (producer)              Approach worker (consumer)
  slots.acquire()   # P(empty)      v = lane.dequeue()
  lane.enqueue(v)                   slots.release()  # V(empty)
```

When a lane is full, its generator blocks. The dashboard shows "producer blocked xN" on that lane. Emergency vehicles are the exception: they join a full lane without a slot, so an ambulance is never stuck behind a blocked producer.

### Intersection access protocol

Each approach worker calls `IntersectionManager.request_access(direction)` for its own movement. In a paired phase (N+S or E+W), two worker threads make this call at the same time. Three independent checks run in this order:

1. **Banker's Algorithm gate**: the movement claims its entry zone, then its exit zone. Each step is granted only if the state stays safe.
2. **Semaphore**: wait for a free movement slot (capacity 2).
3. **Mutex critical section**: check the conflict matrix and record the occupant.

### Banker's Algorithm resource model

The box is split into four quadrant zones, one instance each. Traffic keeps left. A left turn uses only the entry zone, a through movement uses two zones, and a right turn needs a third zone because it cuts across the oncoming lane:

| Movement | Entry zone | Exit zone | Right-turn zone |
|---|---|---|---|
| N (southbound) | NE | SE | SW |
| S (northbound) | SW | NW | NE |
| E (westbound) | SE | SW | NW |
| W (eastbound) | NW | NE | SE |

Opposite movements use disjoint zones, so they can be inside together. Perpendicular movements share a zone, which is exactly the conflict matrix (a test checks the two agree). If N, E and S each held their entry zone and W took its entry zone too, every movement would wait for the next one's zone: a circular wait, which is gridlock. Banker's Algorithm refuses W's step because the state would be unsafe (`test_four_way_gridlock_is_avoided`).

**Right turns.** The right-turn zone is the entry zone of the opposite approach. If N and S share a green and both have a right turn, N would hold NE+SE and wait for SW while S holds SW+NW and waits for NE: a deadlock with only two movements. This is handled as follows:

* Before each phase a worker declares its maximum claim (`declare_claim`): three zones if its lane contains a right turn, otherwise two. The scheduler's pick asks first. If the partner's requests would be unsafe, the partner is delayed to a later phase.
* When a right-turning vehicle reaches the stop line, the worker calls `request_turn`. If oncoming traffic holds the zone, the vehicle waits and turns after the oncoming approach has finished, even if its own green has run out. This wait always ends because the state is safe.
* If a right turn joins a lane during the phase and raising the claim would be unsafe, the worker gives up its green and the vehicle goes in a later phase.

So Banker's denies requests in normal runs; the dashboard shows the counts. The Resource Allocation Graph (`synchronization/resource_graph.py`) draws who holds and who waits for each zone. Every zone has one instance, so a cycle means deadlock.

Every vehicle that enters the box is checked again. If it entered without its movement holding the zone, or while a conflicting vehicle was still inside, `violations` is incremented. Test TC-08 verifies that this counter stays at 0.

Locks are never held while sleeping or rendering, as TRD 4.3 requires.

## 4. Signal phases

```
per worker:  request_access(d) → GREEN(d) → YELLOW(d) → own vehicles out of box → release(d)
controller:  all workers done → ALL-RED → next phase
```

* **Green time** follows FR-09: `G = min(Gmax, max(Gmin, N·Tv + Ts))`. Round Robin uses the scheduler's `time_quantum` instead.
* **Gap-out**: green ends early when the lane empties, so no green time is wasted on an empty road.
* **Paired phases**: the scheduler picks a lane; the opposite lane shares the green if it has traffic.
* One vehicle is released every `Tv` seconds, on a fixed schedule, so release times do not drift with the polling interval. Each vehicle occupies the box for exactly `CROSS_TIME` seconds.
* If a scheduler raises any error, the controller logs it once and uses a fallback rotation for that decision.

## 5. Emergency preemption

1. An ambulance or fire truck is enqueued, and the lane pushes it onto the emergency channel.
2. `EmergencyMonitor` detects it and calls `controller.request_preemption(dir)`.
3. If another approach is green, the controller ends that green early (both lanes of a paired phase), then runs **yellow**, **all-red**, and waits until the box is clear. Conflicting traffic is never let in abruptly.
4. The emergency approach gets green until the emergency vehicle has entered the box. Vehicles queued ahead of it go first, because the lane is FIFO.
5. Normal scheduling resumes.

If the emergency vehicle is on the approach that is already green, the controller extends that green instead of preempting.

## 6. Integration contracts

```python
# scheduling/scheduler.py
class Scheduler:
    time_quantum = None                  # set to a number for Round Robin
    def schedule(self, lane_requests):   # list[LaneRequest], non-empty lanes only
        ...                              # return a LaneRequest or a direction string

# LaneRequest fields (models/lane_request.py):
#   direction, queue_length, oldest_arrival, estimated_clear_time,
#   max_priority, has_emergency, last_served, request_time, waiting_time

# synchronization/bankers_algorithm.py
BankersAlgorithm(resource_names, totals, max_claims)
    .request_resources(pid, vector) -> bool
    .release_resources(pid)
    .declare_claim(pid, vector) -> bool
    .is_safe() -> (bool, safe_sequence)

# analytics/metrics.py
MetricsCalculator().compute(completed_vehicles, sim_time, busy_time) -> dict
```

Each completed `Vehicle` carries `arrival_time`, `start_time`, `waiting_time` and `completion_time`. `IntersectionManager.busy_time()` gives the active intersection time used for the utilization metric.

## 7. Test evidence

| TRD test | Test |
|---|---|
| TC-01, TC-02 | `test_tc01_tc02_start_and_vehicles_enter_correct_queues` |
| TC-07 | `test_tc07_safe_preemption` (checks yellow before emergency green, no violations, normal scheduling resumes) |
| TC-08 | `test_tc08_conflicting_access_never_simultaneous`, `test_conflict_guard_is_independent_of_semaphore`, `test_opposite_approaches_share_green_on_separate_threads` |
| TC-10, TC-11 | `test_tc10_tc11_pause_and_resume` |
| TC-12 | `test_tc12_reset_clears_state` |
| TC-13 | `test_tc13_heavy_traffic_stays_valid` |
| TC-14 | `test_tc14_runtime_algorithm_switch` |
| TC-09 | `BankersTests` (textbook safe/unsafe states, rollback, release, four-way gridlock, concurrent requests) |
| Robustness | `RobustnessTests`, `TimingTests` (intensity back from 0, scheduler errors, restart after stop, ambulance with a full lane, exact crossing times) |
| Mutex, semaphore | `MutexTests`, `SemaphoreTests` |
| TC-03 to TC-06 | `tests/test_scheduling.py` (FCFS, SJF, Round Robin, Priority) |
| Turning, RAG | `tests/test_turning.py` |
| Metrics, comparison | `tests/test_analytics.py` |
