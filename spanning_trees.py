"""Find a minimum spanning tree of an undirected GRT graph using Kruskal's algorithm."""

import argparse
import json
import math
from contextlib import closing
from itertools import chain
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterator, NamedTuple

from grt_sqlite import GRT


class Edge(NamedTuple):
    source: str
    target: str
    weight: int | float


class WeightedGraph(NamedTuple):
    nodes: tuple[str, ...]
    edges: tuple[Edge, ...]


class SpanningTree(NamedTuple):
    nodes: tuple[str, ...]
    edges: tuple[Edge, ...]
    total_weight: int | float

    def as_dict(self):
        return {
            "nodes": self.nodes,
            "edges": [edge._asdict() for edge in self.edges],
            "total_weight": self.total_weight,
        }


def read_graph(graph: GRT) -> WeightedGraph:
    """Take a snapshot so an interactive session can reuse the same graph."""
    nodes = {key for (key,) in graph.database.get_all_node_keys()}
    if not nodes:
        raise ValueError("The graph has no nodes.")

    edges = {}
    for source, target, properties in graph.database.get_all_edges():
        if source not in nodes or target not in nodes:
            raise ValueError(f"Edge {source} -- {target} refers to a missing node.")
        if source == target:
            continue
        try:
            weight = json.loads(properties)["weight"]
        except (TypeError, KeyError, json.JSONDecodeError) as error:
            raise ValueError(f"Missing weight on edge {source} -- {target}.") from error
        if type(weight) not in (int, float) or (
            isinstance(weight, float) and not math.isfinite(weight)
        ):
            raise ValueError(f"Invalid weight on edge {source} -- {target}.")

        # GRT can store both directions of the same undirected edge.
        pair = frozenset((source, target))
        if pair in edges and edges[pair].weight != weight:
            raise ValueError(f"Conflicting weights for edge {source} -- {target}.")
        edges.setdefault(pair, Edge(source, target, weight))

    return WeightedGraph(tuple(sorted(nodes)), tuple(edges.values()))


def _edge_order(edge):
    return edge.weight, edge.source, edge.target


def _kruskal_indices(nodes, edges, prefix=(), start=0):
    """Join components in weight order. Enumeration can fix a prefix of edges."""
    parent = {node: node for node in nodes}
    size = dict.fromkeys(nodes, 1)

    def root(node):
        while node != parent[node]:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    chosen = []
    for index in chain(prefix, range(start, len(edges))):
        edge = edges[index]
        a, b = root(edge.source), root(edge.target)
        if a == b:
            continue  # This edge would close a cycle.
        if size[a] > size[b]:
            a, b = b, a
        parent[a] = b
        size[b] += size[a]
        chosen.append(index)
        if len(chosen) == len(nodes) - 1:
            break

    return chosen if len(chosen) == len(nodes) - 1 else None


def _build_tree(nodes, edges, indices):
    chosen = tuple(edges[i] for i in indices)
    return SpanningTree(nodes, chosen, sum(edge.weight for edge in chosen))


def kruskal_mst(
    graph: GRT | WeightedGraph, *, path=(), included_nodes=None, excluded_edges=()
) -> SpanningTree:
    """Minimize tree weight on the allowed subgraph while retaining a simple path.

    The path is an ordered sequence of node keys. Exclusions are undirected
    endpoint pairs. Omitting all constraints gives the ordinary MST.
    """
    nodes, edges = graph if isinstance(graph, WeightedGraph) else read_graph(graph)
    if included_nodes is not None:
        allowed = set(included_nodes)
        if not allowed.issubset(nodes):
            raise ValueError("The selection contains an unknown node.")
        nodes = tuple(node for node in nodes if node in allowed)
        edges = [e for e in edges if e.source in allowed and e.target in allowed]
    if not nodes:
        raise ValueError("Select at least one node.")
    if excluded_edges:
        blocked = {frozenset(pair) for pair in excluded_edges}
        edges = [e for e in edges if frozenset((e.source, e.target)) not in blocked]

    edges = sorted(edges, key=_edge_order)
    required = []
    if path:
        if len(set(path)) != len(path):
            raise ValueError("A path cannot visit the same node twice.")
        if not set(path).issubset(nodes):
            raise ValueError("Every node on the path must be in the subgraph.")
        by_pair = {frozenset((e.source, e.target)): i for i, e in enumerate(edges)}
        for a, b in zip(path, path[1:]):
            index = by_pair.get(frozenset((a, b)))
            if index is None:
                raise ValueError(f"The subgraph has no edge between {a} and {b}.")
            required.append(index)

    # Joining the path first contracts it into one component. Kruskal then
    # adds the cheapest available edges that connect different components.
    indices = _kruskal_indices(nodes, edges, prefix=required)
    if indices is None:
        raise ValueError("The graph is disconnected. Include more edges or remove isolated nodes.")
    return _build_tree(nodes, edges, indices)


def spanning_trees(graph: GRT) -> Iterator[SpanningTree]:
    """Yield every spanning tree once. The first is Kruskal's minimum tree."""
    nodes, edges = read_graph(graph)
    edges = sorted(edges, key=_edge_order)
    indices = _kruskal_indices(nodes, edges)
    if indices is None:
        return

    while True:
        yield _build_tree(nodes, edges, indices)

        # Advance in lexicographic order of edge indices. Keep the longest
        # possible prefix, increase the next index, then take the first valid
        # completion. If the remaining edges cannot connect it, back up again.
        while indices:
            start = indices.pop() + 1
            if len(edges) - start < len(nodes) - 1 - len(indices):
                continue
            successor = _kruskal_indices(nodes, edges, indices, start)
            if successor is not None:
                indices = successor
                break
        else:
            return


def find_minimum_tree(trees, output=None) -> tuple[SpanningTree, int, int]:
    """Compare all tree totals in one pass, optionally writing each tree as JSONL."""
    best = None
    count = ties = 0
    for tree in trees:
        count += 1
        if output is not None:
            output.write(json.dumps(tree.as_dict(), separators=(",", ":")) + "\n")
        if best is None or tree.total_weight < best.total_weight:
            best, ties = tree, 1
        elif tree.total_weight == best.total_weight:
            ties += 1

    if best is None:
        raise ValueError("The graph is disconnected. No spanning tree exists.")
    return best, count, ties


def _save_results(graph, save_all=False):
    # Only replace previous results after the calculation finishes successfully.
    with TemporaryDirectory(dir=graph.directory) as work:
        all_path = Path(work) / "spanning_trees.jsonl"
        best_path = Path(work) / "minimum_tree.json"
        if save_all:
            with all_path.open("w", encoding="utf-8") as output:
                best, count, ties = find_minimum_tree(spanning_trees(graph), output)
        else:
            best = kruskal_mst(graph)
            count = ties = None
        best_path.write_text(
            json.dumps(best.as_dict(), indent=2) + "\n", encoding="utf-8"
        )
        if save_all:
            all_path.replace(graph.directory / all_path.name)
        best_path.replace(graph.directory / best_path.name)
    return best, count, ties


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="The default saves one minimum tree to minimum_tree.json. "
        "With --save-all the number of trees can grow exponentially.",
    )
    parser.add_argument(
        "--directory",
        type=Path,
        default=Path("random_graph"),
        help="folder containing graph.db (default random_graph)",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--save-all",
        action="store_true",
        help="enumerate every spanning tree and write spanning_trees.jsonl",
    )
    mode.add_argument(
        "--minimum-only",
        dest="save_all",
        action="store_false",
        help="use Kruskal's algorithm to find one minimum tree (default)",
    )
    parser.set_defaults(save_all=False)
    args = parser.parse_args()
    directory = args.directory
    if not (directory / "graph.db").is_file():
        parser.error(f"No graph.db found in {directory}")

    try:
        with closing(GRT(directory)) as graph:
            best, count, ties = _save_results(graph, args.save_all)
    except (ValueError, OSError) as error:
        parser.error(str(error))

    if args.save_all:
        print(f"Spanning trees examined: {count}")
        print(f"Trees with minimum weight: {ties}")
        print(f"All trees saved to {directory / 'spanning_trees.jsonl'}")
    print(f"Minimum total weight: {best.total_weight}")
    for edge in best.edges:
        print(f"  {edge.source} -- {edge.target}  (weight {edge.weight})")
    print(f"Selected tree saved to {directory / 'minimum_tree.json'}")


if __name__ == "__main__":
    main()
