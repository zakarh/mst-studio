import json
import unittest
from contextlib import closing, redirect_stdout
from io import StringIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from generate_graph import generate_graph
from graph_ui import solve_selection
from grt_sqlite import GRT
from spanning_trees import find_minimum_tree, kruskal_mst, main, read_graph, spanning_trees


class SpanningTreeTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.graph = self.enterContext(closing(GRT(directory)))

    def test_default_command_skips_enumeration(self):
        generate_graph(self.graph, 5, probability=1, seed=42)
        directory = self.graph.directory
        with (
            patch("sys.argv", ["spanning_trees.py", "--directory", str(directory)]),
            patch("spanning_trees.spanning_trees", side_effect=AssertionError),
            redirect_stdout(StringIO()),
        ):
            main()

        saved = json.loads((directory / "minimum_tree.json").read_text())
        self.assertEqual(saved["total_weight"], kruskal_mst(self.graph).total_weight)
        self.assertFalse((directory / "spanning_trees.jsonl").exists())

    def test_kruskal_skips_cycle_before_connecting_last_node(self):
        for key in "abcd":
            self.graph.nodes.create(key)
        for a, b, weight in [
            ("a", "d", 9),
            ("c", "d", 4),
            ("a", "c", 3),
            ("b", "c", 2),
            ("a", "b", 1),
        ]:
            self.graph.edges.create(a, b, {"weight": weight})
        tree = kruskal_mst(self.graph)
        self.assertEqual([edge.weight for edge in tree.edges], [1, 2, 4])
        self.assertEqual(tree.total_weight, 7)

    def test_fixed_path_on_partial_graph(self):
        for key in "abcde":
            self.graph.nodes.create(key)
        for a, b, weight in [
            ("a", "b", 20), ("b", "c", 8), ("c", "a", 1),
            ("a", "d", 2), ("b", "d", 4), ("e", "a", 1),
        ]:
            self.graph.edges.create(a, b, {"weight": weight})
        graph = read_graph(self.graph)
        selection = {
            "nodes": list("abcd"),
            "path": list("cba"),
            "excluded_edges": [["d", "a"]],
        }
        tree = solve_selection(graph, selection)
        self.assertEqual(tree["path"], list("cba"))
        self.assertEqual(tree["nodes"], tuple("abcd"))
        self.assertEqual([edge["weight"] for edge in tree["edges"]], [8, 20, 4])
        self.assertEqual(tree["total_weight"], 32)
        self.assertEqual(kruskal_mst(self.graph).total_weight, 8)
        self.assertEqual(read_graph(self.graph), graph)

    def test_ui_without_a_path_matches_default_kruskal(self):
        generate_graph(self.graph, 10, seed=42)
        graph = read_graph(self.graph)
        expected = {**kruskal_mst(self.graph).as_dict(), "path": []}
        self.assertEqual(solve_selection(graph, {}), expected)
        selection = {"nodes": list(graph.nodes), "path": [], "excluded_edges": []}
        self.assertEqual(solve_selection(graph, selection), expected)

    def test_ui_without_a_path_respects_subgraph_edits(self):
        for key in "abcd":
            self.graph.nodes.create(key)
        for a, b, weight in [("a", "b", 1), ("b", "c", 2), ("a", "c", 5), ("c", "d", 1)]:
            self.graph.edges.create(a, b, {"weight": weight})
        graph = read_graph(self.graph)
        selection = {"nodes": list("abc"), "path": [], "excluded_edges": [["b", "a"]]}
        tree = solve_selection(graph, selection)
        self.assertEqual(tree["nodes"], tuple("abc"))
        self.assertEqual(tree["total_weight"], 7)
        self.assertEqual(tree["path"], [])
        self.assertEqual(solve_selection(graph, {"nodes": ["a"]})["total_weight"], 0)
        with self.assertRaisesRegex(ValueError, "at least one node"):
            solve_selection(graph, {"nodes": []})
        with self.assertRaisesRegex(ValueError, "disconnected"):
            solve_selection(graph, {"nodes": ["a", "d"]})

    def test_invalid_path_or_disconnected_selection(self):
        for key in "abc":
            self.graph.nodes.create(key)
        self.graph.edges.create("a", "b", {"weight": 1})
        self.graph.edges.create("b", "c", {"weight": 2})
        graph = read_graph(self.graph)
        for path, nodes, excluded, message in [
            ("a", "abc", [], "at least two"),
            ("aba", "abc", [], "twice"),
            ("ac", "abc", [], "no edge"),
            ("ab", "ac", [], "in the subgraph"),
            ("ab", "abc", [["b", "a"]], "no edge"),
            ("ab", "abc", [["c", "b"]], "disconnected"),
        ]:
            with self.subTest(path=path, nodes=nodes, excluded=excluded):
                with self.assertRaisesRegex(ValueError, message):
                    solve_selection(graph, {
                        "path": list(path), "nodes": list(nodes), "excluded_edges": excluded,
                    })

    def test_triangle_includes_heavier_tree_and_two_minima(self):
        for key in "abc":
            self.graph.nodes.create(key)
        self.graph.edges.create("a", "b", {"weight": -2})
        self.graph.edges.create("b", "a", {"weight": -2})  # same undirected edge
        self.graph.edges.create("b", "c", {"weight": 5})
        self.graph.edges.create("a", "c", {"weight": 5})
        self.graph.edges.create("c", "c", {"weight": -100})

        trees = list(spanning_trees(self.graph))
        self.assertEqual(sorted(t.total_weight for t in trees), [3, 3, 10])
        self.assertEqual(kruskal_mst(self.graph), trees[0])
        output = StringIO()
        # Compare in reverse order to exercise replacement of a heavier tree.
        best, count, ties = find_minimum_tree(reversed(trees), output)
        self.assertEqual((best.total_weight, count, ties), (3, 3, 2))
        saved = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([t["total_weight"] for t in saved], [10, 3, 3])

    def test_complete_graph(self):
        generate_graph(self.graph, 5, probability=1, seed=42)
        trees = list(spanning_trees(self.graph))
        self.assertEqual(len(trees), 125)  # Cayley's formula for K5
        self.assertEqual(len({frozenset(t.edges) for t in trees}), 125)
        for tree in trees:
            self.assertEqual(len(tree.edges), 4)
            self.assertEqual(tree.total_weight, sum(e.weight for e in tree.edges))
            reached = {"1"}
            for _ in tree.edges:
                for a, b, _ in tree.edges:
                    if a in reached or b in reached:
                        reached.update((a, b))
            self.assertEqual(reached, set(tree.nodes))
        self.assertEqual(trees[0].total_weight, min(t.total_weight for t in trees))
        self.assertEqual(kruskal_mst(self.graph), trees[0])

    def test_single_node(self):
        self.graph.nodes.create("a")
        tree, count, ties = find_minimum_tree(spanning_trees(self.graph))
        self.assertEqual((tree.edges, tree.total_weight, count, ties), ((), 0, 1, 1))
        self.assertEqual(kruskal_mst(self.graph), tree)

    def test_disconnected_graph(self):
        generate_graph(self.graph, 3, probability=0, connected=False)
        self.assertEqual(list(spanning_trees(self.graph)), [])
        with self.assertRaisesRegex(ValueError, "disconnected"):
            find_minimum_tree(spanning_trees(self.graph))
        with self.assertRaisesRegex(ValueError, "disconnected"):
            kruskal_mst(self.graph)

    def test_missing_weight(self):
        self.graph.nodes.create("a")
        self.graph.nodes.create("b")
        self.graph.edges.create("a", "b")
        with self.assertRaisesRegex(ValueError, "Missing weight"):
            list(spanning_trees(self.graph))


if __name__ == "__main__":
    unittest.main()
