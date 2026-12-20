# MST Studio

Build a weighted, undirected graph in SQLite and use Kruskal’s algorithm to find
a minimum spanning tree (MST). The tree connects every included node without
cycles and minimizes the sum of its edge weights. You can also require a path
or limit the calculation to a subgraph.

![MST Studio highlights the minimum spanning tree in green, connecting 10 nodes with 9 edges of total weight 306.](documents/screenshot.png)

## Try the example

Use **Python 3.12 or newer** and a modern browser. The project uses the Python
standard library, so you can run these commands from the project folder without
installing packages.

```powershell
python graph_ui.py --directory example_graph
```

The browser opens [MST Studio](http://127.0.0.1:8765/). Leave the terminal
running while you work. Click **Generate MST** without selecting anything.
The included example has 10 nodes and 16 edges. Its MST has **9 edges and a
total weight of 306**.

To try a constraint, click **Back to selection**, then click node **1** and
node **5**. Click **Generate MST** again. The tree now includes edge 1–5
with weight 98, and the minimum total rises to **349**.

## Work with the graph

| Goal | Action |
| --- | --- |
| Find the full graph’s MST | Click **Reset**, then **Generate MST**. |
| Require a path | In **Draw path**, click an edge or two adjacent nodes. Extend either end without revisiting a node. If you picked just one node, choose a neighbor or clear the path. |
| Limit the graph | In **Edit subgraph**, click nodes or edges to exclude or restore them. You can do this with an empty path. |
| Grow a subgraph from a path | Draw the path, click **Keep only path nodes**, then restore nearby nodes or edges. |
| Remove constraints | **Clear path** keeps your subgraph edits. **Include all** restores excluded items and keeps the path. **Reset** clears both. |
| Inspect the result | Purple edges belong to your path, green edges were added by Kruskal, and dashed items are excluded. Expand **Tree edges** to see individual weights. |
| Save the tree | Click **JSON** to download `minimum_tree.json` or, with a required path, `constrained_mst.json`. The file includes the nodes, edges, total weight, and path. |

Drag nodes to rearrange them, drag empty space to pan, and scroll to zoom.
Use **Weights** to toggle edge labels. Layout and selection changes stay in
the browser tab. They leave the SQLite graph unchanged.

If the subgraph is disconnected, restore edges or exclude unreachable nodes.
At least one node must remain. A single included node has a tree of weight 0.

Press **Ctrl+C** in the terminal to stop the server. Restart it after changing
the database because the UI loads the graph at startup. If port 8765 is busy,
choose another port. To open the printed URL yourself, use `--no-browser`.

```powershell
python graph_ui.py --directory example_graph --port 8766 --no-browser
```

## Generate a graph

```powershell
python generate_graph.py --nodes 20 --probability 0.25 --min-weight 1 --max-weight 100 --seed 42
python graph_ui.py --directory random_graph
```

The generator writes `random_graph/graph.db`. Pass `--directory` to choose a
different folder. All three scripts expect the folder containing `graph.db`.
Running `python graph_ui.py` alone uses `random_graph` if available and
otherwise opens `example_graph`.

| Generator option | Meaning |
| --- | --- |
| `--nodes` | Number of nodes, at least 1. Defaults to 10. |
| `--probability` | Probability from 0 to 1 of adding each remaining edge after connecting the graph. Defaults to 0.2. |
| `--min-weight`, `--max-weight` | Inclusive integer weight range. Defaults to 1 through 100. |
| `--seed` | Reproduce a graph by reusing the seed and settings. Omit it for a fresh random graph. |
| `--allow-disconnected` | Skip the initial spanning tree and apply the probability to every pair. The result may have no MST. |
| `--replace` | Replace existing nodes and edges in the chosen database. Use a new folder to preserve a graph. |

## Run without the browser

```powershell
python spanning_trees.py --directory example_graph
```

This prints one MST and writes `example_graph/minimum_tree.json`. If several
trees tie, Kruskal breaks equal-weight edge ties by endpoint keys. The command
uses the full stored graph, independently of browser selections.

To enumerate **every spanning tree**, including heavier trees, use the
following command on a small graph.

```powershell
python spanning_trees.py --directory example_graph --save-all
```

This also writes `spanning_trees.jsonl` with one tree per line and reports
the number of minimum-weight ties. The example has 1,568 spanning trees and
two minima. Enumeration can consume substantial time and disk space as the
graph grows.

## Run the tests

```powershell
python -m unittest -v
```
