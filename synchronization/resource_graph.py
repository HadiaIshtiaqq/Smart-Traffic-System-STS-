"""
Resource Allocation Graph (RAG) with deadlock detection.

Nodes: processes (movements N, S, E, W) and resources (intersection zones).
Edges: resource -> process   assignment: the process holds the zone
       process  -> resource  request: the process is waiting for the zone

Every zone has a single instance, so a cycle in the graph means deadlock.
Banker's Algorithm avoids such states; this graph shows them.
"""


class ResourceAllocationGraph:
    def __init__(self, resource_names):
        self.resource_names = tuple(resource_names)
        self.processes: tuple = ()
        self.assignments: tuple = ()    # (resource, process)
        self.requests: tuple = ()       # (process, resource)

    def build(self, allocation, requests) -> "ResourceAllocationGraph":
        """``allocation`` and ``requests`` map a process to its resource vector."""
        for vector in (*allocation.values(), *requests.values()):
            if len(vector) != len(self.resource_names):
                raise ValueError(f"vector must have {len(self.resource_names)} entries")
        self.processes = tuple(dict.fromkeys((*allocation, *requests)))
        self.assignments = tuple((r, p) for p, vec in allocation.items()
                                 for r, n in zip(self.resource_names, vec) if n)
        self.requests = tuple((p, r) for p, vec in requests.items()
                              for r, n in zip(self.resource_names, vec) if n)
        return self

    @property
    def edges(self) -> tuple:
        return self.assignments + self.requests

    def find_cycle(self) -> list:
        """Nodes of one cycle (first node repeated at the end), or [] if there is none."""
        graph: dict = {}
        for a, b in self.edges:
            graph.setdefault(a, []).append(b)
        done, path = set(), []

        def visit(node):
            if node in path:
                return path[path.index(node):] + [node]
            if node in done:
                return []
            path.append(node)
            for nxt in graph.get(node, ()):
                cycle = visit(nxt)
                if cycle:
                    return cycle
            path.pop()
            done.add(node)
            return []

        for start in list(graph):
            cycle = visit(start)
            if cycle:
                return cycle
        return []

    def has_deadlock(self) -> bool:
        return bool(self.find_cycle())
