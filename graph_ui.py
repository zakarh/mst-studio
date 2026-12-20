"""Launch the local, browser-based editor for a GRT graph."""

import argparse
import json
import sqlite3
import webbrowser
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from grt_sqlite import GRT
from spanning_trees import kruskal_mst, read_graph


UI = Path(__file__).with_name("ui")
ASSETS = {
    "/": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
}


def solve_selection(graph, selection):
    """Validate the browser selection. Weights always come from the database."""
    def keys(value):
        return isinstance(value, list) and all(isinstance(k, str) for k in value)

    if not isinstance(selection, dict) or ("nodes" in selection and not keys(selection["nodes"])):
        raise ValueError("Select the nodes to include in the subgraph.")
    path = selection.get("path", [])
    if not keys(path) or len(path) == 1:
        raise ValueError("Choose at least two connected nodes or clear the path.")
    excluded = selection.get("excluded_edges", [])
    if not isinstance(excluded, list) or not all(keys(p) and len(p) == 2 for p in excluded):
        raise ValueError("Each excluded edge needs two endpoints.")

    tree = kruskal_mst(
        graph, path=path, included_nodes=selection.get("nodes"), excluded_edges=excluded
    )
    return {**tree.as_dict(), "path": path}


class GraphHandler(BaseHTTPRequestHandler):
    def send_data(self, data, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, value, status=200):
        self.send_data(json.dumps(value).encode(), "application/json", status)

    def do_GET(self):
        if self.path == "/api/graph":
            self.send_json({
                "name": self.server.graph_name,
                "nodes": self.server.graph.nodes,
                "edges": [e._asdict() for e in self.server.graph.edges],
            })
        elif self.path in ASSETS:
            filename, content_type = ASSETS[self.path]
            self.send_data((UI / filename).read_bytes(), content_type)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/api/mst":
            self.send_error(404)
            return
        if self.headers.get_content_type() != "application/json":
            self.send_error(415)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8 * 1024 * 1024:
                raise ValueError("Invalid selection size.")
            selection = json.loads(self.rfile.read(size))
            self.send_json(solve_selection(self.server.graph, selection))
        except ValueError as error:
            self.send_json({"error": str(error)}, 400)


def create_server(directory, port=8765):
    directory = Path(directory).resolve()
    if not (directory / "graph.db").is_file():
        raise ValueError(f"No graph.db found in {directory}")
    with closing(GRT(directory)) as graph:
        snapshot = read_graph(graph)
    server = ThreadingHTTPServer(("127.0.0.1", port), GraphHandler)
    server.graph = snapshot
    server.graph_name = directory.name
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, help="folder containing graph.db")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="print the URL without opening a tab")
    args = parser.parse_args()
    directory = args.directory or (
        Path("random_graph") if Path("random_graph/graph.db").is_file()
        else Path(__file__).with_name("example_graph")
    )
    try:
        server = create_server(directory, args.port)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.error(str(error))

    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Serving {server.graph_name} at {url}  (Ctrl+C to stop)", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
