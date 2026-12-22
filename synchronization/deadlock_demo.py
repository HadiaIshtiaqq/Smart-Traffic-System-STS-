"""
Four-way gridlock, with and without Banker's Algorithm.

N, E, S and W each take their entry zone and then ask for their exit zone.
Used by ``python main.py --deadlock-demo`` and by the dashboard's G panel.
"""

from config import (MOVEMENT_MAX_CLAIMS, MOVEMENT_STEPS, RESOURCE_NAMES, RESOURCE_TOTALS,
                    zone_vector)
from synchronization.bankers_algorithm import BankersAlgorithm
from synchronization.resource_graph import ResourceAllocationGraph

ORDER = ("N", "E", "S", "W")


def gridlock_without_avoidance() -> ResourceAllocationGraph:
    """Every request that finds a free zone is granted: ends in circular wait."""
    return ResourceAllocationGraph(RESOURCE_NAMES).build(
        allocation={d: MOVEMENT_STEPS[d][0] for d in ORDER},
        requests={d: MOVEMENT_STEPS[d][1] for d in ORDER})


def gridlock_with_bankers():
    """Same requests through Banker's. Returns (graph, log lines, everyone finished)."""
    bank = BankersAlgorithm(RESOURCE_NAMES, RESOURCE_TOTALS, MOVEMENT_MAX_CLAIMS)
    waiting, log = {}, []
    none = zone_vector()
    for d in ORDER:
        entry = MOVEMENT_STEPS[d][0]
        zone = RESOURCE_NAMES[entry.index(1)]
        if bank.request_resources(d, entry):
            log.append(f"{d} requests {zone}: GRANTED, safe sequence {' -> '.join(bank.is_safe()[1])}")
        else:
            waiting[d] = entry
            log.append(f"{d} requests {zone}: DENIED, the state would be unsafe - {d} waits")
    graph = ResourceAllocationGraph(RESOURCE_NAMES).build(
        {d: bank.allocation(d) for d in ORDER},
        {d: waiting.get(d, none) for d in ORDER})

    # Let the movements finish in the order the safety algorithm found.
    finished = []
    for d in bank.is_safe()[1]:
        if bank.request_resources(d, bank.need(d)):
            bank.release_resources(d)
            finished.append(d)
    log.append(f"All movements finish in the order {' -> '.join(finished)}")
    return graph, log, len(finished) == len(ORDER)


def print_demo() -> None:
    graph = gridlock_without_avoidance()
    print("1) WITHOUT avoidance: every free zone is handed out at once")
    for zone, d in graph.assignments:
        print(f"   {d} holds {zone}")
    for d, zone in graph.requests:
        print(f"   {d} waits for {zone}")
    print(f"   RAG cycle: {' -> '.join(graph.find_cycle())}   => DEADLOCK\n")
    graph, log, _ = gridlock_with_bankers()
    print("2) WITH Banker's Algorithm")
    for line in log:
        print("   " + line)
    print(f"   RAG cycle: {' -> '.join(graph.find_cycle()) or 'none'}   => NO DEADLOCK")
