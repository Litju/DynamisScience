"""Restricted, user-specified back-door criterion for a single measured stratum."""
from graphlib import CycleError, TopologicalSorter
from itertools import combinations
import re

from .response import Refusal


def reachable(graph, start):
    found, pending = set(start), list(start)
    while pending:
        for node in graph[pending.pop()] - found:
            found.add(node)
            pending.append(node)
    return found


def adjustment(text, exposure, outcome, stratum):
    if len({exposure, outcome, stratum}) != 3:
        raise Refusal("Select distinct treatment, outcome and adjustment columns.")
    edges = []
    for raw in text.split(","):
        edge = re.fullmatch(r"\s*([A-Za-z][A-Za-z0-9_]{0,31})\s*->\s*([A-Za-z][A-Za-z0-9_]{0,31})\s*", raw)
        if not edge:
            raise Refusal("Enter comma-separated arrows such as Z -> X, Z -> Y, X -> Y.")
        edges.append(edge.groups())
    nodes = {node for pair in edges for node in pair}
    if not {"X","Y","Z"} <= nodes or len(nodes) > 32 or len(edges) > 96 or len(set(edges)) != len(edges):
        raise Refusal("Include X, Y and Z with unique arrows. Maximum 32 nodes and 96 arrows.")
    parents = {node:set() for node in nodes}
    for a,b in edges:
        parents[b].add(a)
    try:
        tuple(TopologicalSorter(parents).static_order())
    except CycleError as exc:
        raise Refusal("The proposed causal graph contains a cycle.") from exc
    if "Y" in reachable(parents, {"X"}) or reachable(parents, {"Z"}) & {"X","Y"}:
        raise Refusal("The graph contradicts baseline, treatment and outcome ordering.")

    # Delete outgoing treatment edges, restrict to ancestors of X,Y,Z, then moralize.
    for sources in parents.values():
        sources.discard("X")
    graph = {n:set() for n in reachable(parents, {"X","Y","Z"})}
    for node in graph:
        for a,b in combinations(parents[node] | {node}, 2):
            graph[a].add(b)
            graph[b].add(a)
    for neighbours in graph.values():
        neighbours.discard("Z")
    if "Y" in reachable(graph, {"X"}):
        raise Refusal("Z does not block all back-door paths. Reconsider the stated causes and adjustment set.")
    return dict(schema="baseline-backdoor/1", mapping=dict(X=exposure,Y=outcome,Z=stratum),
                edges=[list(edge) for edge in sorted(edges)], adjusted=["Z"])
