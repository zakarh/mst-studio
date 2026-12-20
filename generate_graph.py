"""Generate a random undirected graph with integer weights in a GRT SQLite database."""

import argparse
import json
import random
from contextlib import closing
from itertools import combinations

from grt_sqlite import GRT


def _random_pairs(node_count, probability, connected, rng):
    """Yield each undirected edge once, with the smaller node ID first."""
    nodes = range(1, node_count + 1)
    tree = set()
    if connected:
        # Attach each new node to one already in the tree.
        order = list(nodes)
        rng.shuffle(order)
        for i in range(1, node_count):
            a, b = order[i], order[rng.randrange(i)]
            pair = (min(a, b), max(a, b))
            tree.add(pair)
            yield pair

    if probability > 0:
        for pair in combinations(nodes, 2):
            if pair not in tree and rng.random() < probability:
                yield pair


def generate_graph(
    graph: GRT,
    node_count: int,
    *,
    probability: float = 0.2,
    min_weight: int = 1,
    max_weight: int = 100,
    seed: int | None = None,
    connected: bool = True,
    replace: bool = False,
) -> int:
    """Store a weighted graph and return its edge count.

    Node keys are strings from "1" through str(node_count). Each edge is stored
    from the lower ID to the higher ID, so use both graph.edges.incoming(key)
    and graph.edges.outgoing(key) to find neighbors. When connected, probability
    applies to pairs left over after building a spanning tree.
    """
    if node_count < 1:
        raise ValueError("node_count must be at least 1")
    if not 0 <= probability <= 1:
        raise ValueError("probability must be between 0 and 1")
    if min_weight > max_weight:
        raise ValueError("min_weight must be at most max_weight")

    rng = random.Random(seed)
    pairs = _random_pairs(node_count, probability, connected, rng)
    nodes = (
        (str(i), json.dumps({"name": f"Node {i}"}))
        for i in range(1, node_count + 1)
    )
    edges = (
        (str(a), str(b), json.dumps({"weight": rng.randint(min_weight, max_weight)}))
        for a, b in pairs
    )

    # GRT uses autocommit. Batch its inserts in one transaction so even a
    # failed replacement leaves the original graph intact.
    db = graph.database
    cursor = db.cursor
    cursor.execute("BEGIN IMMEDIATE")
    try:
        if replace:
            cursor.execute("DELETE FROM edges")
            cursor.execute("DELETE FROM nodes")
        elif cursor.execute(
            "SELECT 1 FROM nodes UNION ALL SELECT 1 FROM edges LIMIT 1"
        ).fetchone():
            raise ValueError(
                "Graph already contains data. Choose another directory or use --replace."
            )

        cursor.executemany(db.create_node_sql(), nodes)
        cursor.executemany(db.create_edge_sql(), edges)
        edge_count = cursor.rowcount
        cursor.execute("COMMIT")
        return edge_count
    finally:
        if db.connection.in_transaction:
            cursor.execute("ROLLBACK")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument("--nodes", type=int, default=10, help="number of nodes")
    parser.add_argument(
        "--directory", default="random_graph", help="output folder for graph.db"
    )
    parser.add_argument(
        "--probability",
        type=float,
        default=0.2,
        help="chance of adding an edge for each pair outside the spanning tree",
    )
    parser.add_argument("--min-weight", type=int, default=1, help="minimum weight")
    parser.add_argument("--max-weight", type=int, default=100, help="maximum weight")
    parser.add_argument("--seed", type=int, help="seed for reproducible graphs")
    parser.add_argument(
        "--allow-disconnected", action="store_true", help="skip the initial spanning tree"
    )
    parser.add_argument(
        "--replace", action="store_true", help="replace existing nodes and edges"
    )
    args = parser.parse_args()

    with closing(GRT(args.directory)) as graph:
        try:
            edge_count = generate_graph(
                graph,
                args.nodes,
                probability=args.probability,
                min_weight=args.min_weight,
                max_weight=args.max_weight,
                seed=args.seed,
                connected=not args.allow_disconnected,
                replace=args.replace,
            )
        except ValueError as error:
            parser.error(str(error))
        print(
            f"Saved {args.nodes} nodes and {edge_count} weighted edges "
            f"to {graph.directory_database}"
        )


if __name__ == "__main__":
    main()
