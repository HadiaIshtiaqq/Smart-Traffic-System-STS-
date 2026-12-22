"""
Banker's Algorithm: deadlock avoidance for the intersection zones.

Processes are movement directions ("N", "S", "E", "W"). Resources are the
intersection zones listed in config.RESOURCE_NAMES, with the instance counts
in config.RESOURCE_TOTALS. Each movement declares its maximum claim up front
(config.MOVEMENT_MAX_CLAIMS).

Data structures (n processes, m resource types):

    Available[m]       free instances of each resource
    Max[n][m]          maximum claim of each process
    Allocation[n][m]   instances currently held by each process
    Need[n][m]         Max - Allocation

Resource-request algorithm (request_resources):
    1. If Request > Need, the process exceeds its declared claim: deny.
    2. If Request > Available, the resources are not free: the process waits.
    3. Pretend to allocate (Available -= Request, Allocation += Request,
       Need -= Request) and run the safety algorithm. If the new state is
       safe, keep the allocation; otherwise roll it back and the process waits.

Safety algorithm (is_safe):
    Work = Available, Finish[i] = False for every process.
    Repeatedly find a process i with Finish[i] == False and Need[i] <= Work,
    then Work += Allocation[i] and Finish[i] = True. The state is safe if
    every process finishes; the order in which they finish is a safe sequence.

All public methods are thread-safe: the signal controller and tests may call
them from different threads.
"""

import threading


def _leq(a, b) -> bool:
    return all(x <= y for x, y in zip(a, b))


def _add(a, b) -> list:
    return [x + y for x, y in zip(a, b)]


def _sub(a, b) -> list:
    return [x - y for x, y in zip(a, b)]


class BankersAlgorithm:
    def __init__(self, resource_names, totals, max_claims):
        self.resource_names = tuple(resource_names)
        self.totals = tuple(int(t) for t in totals)
        m = len(self.resource_names)
        if len(self.totals) != m:
            raise ValueError("totals must have one entry per resource")
        if any(t < 0 for t in self.totals):
            raise ValueError("resource totals cannot be negative")

        self.max_claims = {}
        for pid, claim in dict(max_claims).items():
            claim = tuple(int(c) for c in claim)
            if len(claim) != m:
                raise ValueError(f"max claim of {pid!r} must have {m} entries")
            if any(c < 0 for c in claim):
                raise ValueError(f"max claim of {pid!r} cannot be negative")
            if not _leq(claim, self.totals):
                raise ValueError(f"max claim of {pid!r} exceeds the system totals")
            self.max_claims[pid] = claim

        self._lock = threading.Lock()
        self._available = list(self.totals)
        self._allocation = {pid: [0] * m for pid in self.max_claims}
        self._need = {pid: list(claim) for pid, claim in self.max_claims.items()}
        self.granted = 0
        self.denied = 0

    # ------------------------------------------------------------------
    # Resource-request algorithm
    # ------------------------------------------------------------------
    def request_resources(self, pid, request_vector) -> bool:
        """Grant ``request_vector`` to ``pid`` only if the result is a safe state.

        Returns True when the resources are allocated, False when the process
        must wait (resources busy, the grant would be unsafe, or the request
        exceeds the remaining declared claim).
        """
        request = self._vector(request_vector)
        with self._lock:
            need = self._need_of(pid)
            if not _leq(request, need):
                self.denied += 1
                return False
            if not _leq(request, self._available):
                self.denied += 1
                return False

            # Pretend to allocate, then test safety.
            self._available = _sub(self._available, request)
            self._allocation[pid] = _add(self._allocation[pid], request)
            self._need[pid] = _sub(self._need[pid], request)

            safe, _ = self._safety_check()
            if safe:
                self.granted += 1
                return True

            # Unsafe: restore the old state.
            self._available = _add(self._available, request)
            self._allocation[pid] = _sub(self._allocation[pid], request)
            self._need[pid] = _add(self._need[pid], request)
            self.denied += 1
            return False

    def release_resources(self, pid, release_vector=None) -> None:
        """Return resources held by ``pid``; all of them when no vector is given."""
        with self._lock:
            held = self._allocation_of(pid)
            release = list(held) if release_vector is None else self._vector(release_vector)
            if not _leq(release, held):
                raise ValueError(f"{pid!r} cannot release more than it holds")
            self._available = _add(self._available, release)
            self._allocation[pid] = _sub(held, release)
            self._need[pid] = _add(self._need[pid], release)

    def declare_claim(self, pid, claim) -> bool:
        """Change the maximum claim of ``pid``, only if the state stays safe.

        A movement declares its claim before each phase, and may raise it later
        (a right-turning vehicle joined the lane). Returns False, changing
        nothing, when the new claim could lead to deadlock.
        """
        claim = tuple(self._vector(claim))
        with self._lock:
            held = self._allocation_of(pid)
            if not _leq(claim, self.totals):
                raise ValueError(f"max claim of {pid!r} exceeds the system totals")
            if not _leq(held, claim):
                raise ValueError(f"{pid!r} already holds more than the new claim")
            old_claim, old_need = self.max_claims[pid], self._need[pid]
            self.max_claims[pid], self._need[pid] = claim, _sub(claim, held)
            if self._safety_check()[0]:
                return True
            self.max_claims[pid], self._need[pid] = old_claim, old_need
            self.denied += 1
            return False

    # ------------------------------------------------------------------
    # Safety algorithm
    # ------------------------------------------------------------------
    def is_safe(self):
        """Return ``(safe, safe_sequence)`` for the current state."""
        with self._lock:
            return self._safety_check()

    def _safety_check(self):
        work = list(self._available)
        finish = {pid: False for pid in self.max_claims}
        sequence = []
        progressed = True
        while progressed:
            progressed = False
            for pid in self.max_claims:
                if not finish[pid] and _leq(self._need[pid], work):
                    work = _add(work, self._allocation[pid])
                    finish[pid] = True
                    sequence.append(pid)
                    progressed = True
        return all(finish.values()), sequence

    # ------------------------------------------------------------------
    # Inspection
    # ------------------------------------------------------------------
    def snapshot(self) -> dict:
        """Copy of Available, Max, Allocation and Need plus the safety result."""
        with self._lock:
            safe, sequence = self._safety_check()
            return {
                "resources": self.resource_names,
                "available": tuple(self._available),
                "max": dict(self.max_claims),
                "allocation": {p: tuple(v) for p, v in self._allocation.items()},
                "need": {p: tuple(v) for p, v in self._need.items()},
                "safe": safe,
                "safe_sequence": tuple(sequence),
                "granted": self.granted,
                "denied": self.denied,
            }

    @property
    def available(self) -> tuple:
        with self._lock:
            return tuple(self._available)

    def allocation(self, pid) -> tuple:
        with self._lock:
            return tuple(self._allocation_of(pid))

    def need(self, pid) -> tuple:
        with self._lock:
            return tuple(self._need_of(pid))

    # ------------------------------------------------------------------
    def _vector(self, vector) -> list:
        vector = [int(v) for v in vector]
        if len(vector) != len(self.resource_names):
            raise ValueError(f"vector must have {len(self.resource_names)} entries")
        if any(v < 0 for v in vector):
            raise ValueError("vector entries cannot be negative")
        return vector

    def _need_of(self, pid) -> list:
        if pid not in self._need:
            raise KeyError(f"unknown process {pid!r}")
        return self._need[pid]

    def _allocation_of(self, pid) -> list:
        if pid not in self._allocation:
            raise KeyError(f"unknown process {pid!r}")
        return self._allocation[pid]
