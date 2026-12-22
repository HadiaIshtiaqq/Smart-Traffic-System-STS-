"""
Common scheduling interface - the integration contract agreed in TRD 5.4.

The signature must stay stable because the SignalController calls it.

    schedule(lane_requests: list[LaneRequest]) -> LaneRequest | str

* ``lane_requests`` contains one entry per NON-EMPTY lane (see
  models/lane_request.py for the fields).
* Return the chosen LaneRequest (or its direction string). It must be one of
  the given requests; otherwise the controller ignores it.
* ``time_quantum``: if not None, the controller gives the chosen lane exactly
  this green time (Round Robin). If None, the dynamic green-time formula
  G = min(Gmax, max(Gmin, N*Tv + Ts)) is used.
"""


from config import DIRECTIONS


def tie_break(request) -> tuple:
    """Last resort when two lanes are equal: least recently served, then N, S, E, W."""
    return request.last_served, DIRECTIONS.index(request.direction)


class Scheduler:
    name = "BASE"
    time_quantum = None

    def schedule(self, lane_requests):
        raise NotImplementedError
