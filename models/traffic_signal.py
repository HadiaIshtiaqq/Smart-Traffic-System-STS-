"""Traffic signal state model (SDD 3.8)."""

from enum import Enum


class SignalState(str, Enum):
    RED = "RED"
    YELLOW = "YELLOW"
    GREEN = "GREEN"


class TrafficSignal:
    """One signal head per approach. Changed only through SignalController._set_signal (under its lock)."""

    def __init__(self, direction: str):
        self.direction = direction
        self.state = SignalState.RED
        self.changed_at = 0.0

    def set(self, state: SignalState, now: float) -> None:
        self.state = state
        self.changed_at = now

    def __repr__(self) -> str:
        return f"TrafficSignal({self.direction}={self.state.value})"
