"use strict";

const $ = id => document.getElementById(id);
const canvas = $("canvas");
const nodes = new Map();
const edges = [];
const historySteps = [];
let path = [], result = null, editing = false, busy = false;
let zoom = 1, panX = 0, panY = 0, drag = null, noticeTimer;

function svg(parent, tag, attrs = {}, text = "") {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attrs)) element.setAttribute(name, value);
  if (text !== "") element.textContent = text;
  parent.append(element);
  return element;
}

function part(parent, tag, text, className = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  element.className = className;
  parent.append(element);
  return element;
}

function notice(message) {
  clearTimeout(noticeTimer);
  $("notice").textContent = message;
  $("notice").hidden = !message;
  noticeTimer = setTimeout(() => $("notice").hidden = true, 3100);
}

function error(message) {
  $("error").textContent = message;
  $("error").hidden = !message;
}

// Keep model references on the SVG groups so keys can contain arbitrary text.
function itemGroup(item, layer, label) {
  const group = svg($(layer), "g", {role: "button", tabindex: 0, "aria-label": label});
  item.group = group;
  group.item = item;
  svg(group, "title", {}, label);
  group.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      select(item);
    }
  });
  group.addEventListener("click", event => {
    if (event.detail === 0) select(item);
  });
  return group;
}

function buildGraph(data) {
  $("name").textContent = data.name;
  $("summary").textContent = data.nodes.length + " nodes · " + data.edges.length + " edges";
  for (const key of data.nodes) {
    const node = {key, links: new Map(), included: true};
    nodes.set(key, node);
    const group = itemGroup(node, "points", "Node " + key);
    svg(group, "circle", {class: "halo", r: 32});
    svg(group, "circle", {class: "disc", r: 23});
    const label = svg(group, "text", {}, key);
    if (key.length > 3) {
      label.setAttribute("textLength", 34);
      label.setAttribute("lengthAdjust", "spacingAndGlyphs");
    }
  }
  for (const {source, target, weight} of data.edges) {
    const a = nodes.get(source), b = nodes.get(target);
    const edge = {a, b, weight, blocked: false};
    edges.push(edge);
    a.links.set(b, edge);
    b.links.set(a, edge);
    const group = itemGroup(edge, "lines", "Edge " + source + " to " + target + ", weight " + weight);
    edge.link = svg(group, "line", {class: "link"});
    edge.hit = svg(group, "line", {class: "hit"});
    edge.badge = svg(group, "g", {class: "badge"});
    const width = Math.max(26, String(weight).length * 8 + 12);
    svg(edge.badge, "rect", {x: -width/2, y: -11, width, height: 22, rx: 6});
    svg(edge.badge, "text", {}, weight);
  }
  layout();
  render();
}

// A deterministic spring layout. Weights affect Kruskal, never the spacing.
function layout() {
  const list = [...nodes.values()];
  const count = list.length;
  const width = Math.max(180, canvas.clientWidth - Math.min(210, canvas.clientWidth * .25));
  const height = Math.max(160, canvas.clientHeight - Math.min(264, canvas.clientHeight * .48));
  const radius = Math.sqrt(count);
  list.forEach((n, i) => {
    const angle = i * 2.399963;
    n.x = Math.cos(angle) * Math.sqrt(i);
    n.y = Math.sin(angle) * Math.sqrt(i);
  });
  const iterations = count > 240 ? 0 : count > 75 ? 65 : 190;
  for (let step = 0; step < iterations; step++) {
    for (const n of list) { n.dx = -n.x * .24; n.dy = -n.y * .24; }
    for (let i = 0; i < count; i++) {
      const a = list[i];
      for (let j = 0; j < i; j++) {
        const b = list[j];
        const x = a.x - b.x, y = a.y - b.y;
        const f = 1 / Math.max(.001, x*x + y*y);
        a.dx += x*f; a.dy += y*f;
        b.dx -= x*f; b.dy -= y*f;
      }
    }
    for (const {a, b} of edges) {
      const x = a.x - b.x, y = a.y - b.y;
      const f = Math.hypot(x, y) * .56;
      a.dx -= x*f; a.dy -= y*f;
      b.dx += x*f; b.dy += y*f;
    }
    const limit = radius * .095 * (1 - step / iterations);
    for (const n of list) {
      const factor = Math.min(.17, limit / (Math.hypot(n.dx, n.dy) || 1));
      n.x += n.dx * factor;
      n.y += n.dy * factor;
    }
  }
  // Align the long axis of the graph with the long axis of the workspace.
  let xx = 0, xy = 0, yy = 0;
  for (const n of list) { xx += n.x*n.x; xy += n.x*n.y; yy += n.y*n.y; }
  const angle = -.5 * Math.atan2(2*xy, xx - yy) + (height > width ? Math.PI/2 : 0);
  for (const n of list) {
    const x = n.x, y = n.y;
    n.x = x * Math.cos(angle) - y * Math.sin(angle);
    n.y = x * Math.sin(angle) + y * Math.cos(angle);
  }
  for (const [axis, span] of [["x", width], ["y", height]]) {
    const coords = list.map(n => n[axis]);
    const lo = Math.min(...coords), hi = Math.max(...coords);
    const scale = span / Math.max(hi - lo, .8);
    for (const n of list) n[axis] = (n[axis] - (lo + hi)/2) * scale;
  }
  if (count < 50 && edges.length < 120) separateItems(list, width, height);
  positionGraph();
  fit();
}

// Enforce clearance in screen pixels after stretching the spring layout to fit.
function separateItems(list, width, height) {
  const gap = Math.min(140, Math.sqrt((width * height) / list.length) * .93);
  for (let pass = 0; pass < 35; pass++) {
    for (const node of list) {
      for (const other of list) {
        if (node === other) continue;
        const dx = node.x-other.x, dy = node.y-other.y;
        const d = Math.hypot(dx, dy) || 1;
        if (d < gap) {
          node.x += .4 * dx * (gap-d)/d;
          node.y += .4 * dy * (gap-d)/d;
        }
      }
      for (const {a,b} of edges) {
        if (node === a || node === b) continue;
        const dx = b.x-a.x, dy = b.y-a.y;
        const t = ((node.x-a.x)*dx + (node.y-a.y)*dy) / (dx*dx + dy*dy || 1);
        if (t <= 0 || t >= 1) continue;
        const x = node.x-a.x-t*dx, y = node.y-a.y-t*dy;
        const d = Math.hypot(x,y) || 1;
        const push = Math.max(0, gap*.55-d) * .3/d;
        node.x += push*x; node.y += push*y;
        a.x -= (1-t)*push*x; a.y -= (1-t)*push*y;
        b.x -= t*push*x; b.y -= t*push*y;
      }
    }
    for (const n of list) {
      n.x = Math.max(-width/2, Math.min(width/2,n.x));
      n.y = Math.max(-height/2, Math.min(height/2,n.y));
    }
  }
}

function distanceToLink(x, y, {a, b}) {
  const dx = b.x - a.x, dy = b.y - a.y;
  const t = Math.max(0, Math.min(1, ((x-a.x)*dx + (y-a.y)*dy) / (dx*dx + dy*dy || 1)));
  return Math.hypot(a.x + t*dx - x, a.y + t*dy - y);
}

function positionGraph() {
  for (const n of nodes.values()) n.group.setAttribute("transform", translate(n.x, n.y));
  const labels = [];
  for (const edge of edges) {
    const {a, b} = edge;
    for (const line of [edge.link, edge.hit]) {
      line.setAttribute("x1", a.x); line.setAttribute("y1", a.y);
      line.setAttribute("x2", b.x); line.setAttribute("y2", b.y);
    }
    // Slide a label along its own edge to avoid crossings and other labels.
    let best = -Infinity, label;
    for (const t of [.5, .4, .6, .32, .68, .24, .76]) {
      const x = a.x + (b.x-a.x)*t, y = a.y + (b.y-a.y)*t;
      let score = 1;
      if (edges.length < 180) {
        for (const n of nodes.values()) score = Math.min(score, Math.hypot(x-n.x, y-n.y)/49);
        for (const p of labels) score = Math.min(score, Math.hypot(x-p.x, y-p.y)/39);
        for (const e of edges) if (e !== edge) score = Math.min(score, distanceToLink(x,y,e)/21);
      }
      if (score > best) { best = score; label = {x,y}; }
      if (score === 1) break;
    }
    labels.push(label);
    edge.badge.setAttribute("transform", translate(label.x, label.y));
  }
}

function translate(x, y) { return "translate(" + x + " " + y + ")"; }

function view() {
  $("stage").setAttribute("transform",
    translate(canvas.clientWidth/2 + panX, canvas.clientHeight/2 + panY) + " scale(" + zoom + ")");
  $("scale").textContent = Math.round(100*zoom) + "%";
}

function fit() {
  const list = [...nodes.values()];
  const xs = list.map(n => n.x), ys = list.map(n => n.y);
  const left = Math.min(...xs), right = Math.max(...xs);
  const top = Math.min(...ys), bottom = Math.max(...ys);
  zoom = Math.min(1, (canvas.clientWidth-24)/(right-left+68), (canvas.clientHeight-184)/(bottom-top+68));
  panX = -(left+right)/2 * zoom;
  panY = -(top+bottom)/2 * zoom;
  view();
}
function zoomAt(factor, x=0, y=0) {
  const next = Math.max(.12, Math.min(6, zoom * factor));
  panX = x - (x-panX) * next/zoom;
  panY = y - (y-panY) * next/zoom;
  zoom = next;
  view();
}

canvas.addEventListener("wheel", event => {
  event.preventDefault();
  const rect = canvas.getBoundingClientRect();
  zoomAt(event.deltaY < 0 ? 1.12 : 1/1.12,
    event.clientX - rect.left - rect.width/2, event.clientY - rect.top - rect.height/2);
}, {passive: false});
canvas.addEventListener("pointerdown", event => {
  if (event.button || drag) return;
  const item = event.target.closest("[role=button]")?.item;
  drag = {item, id: event.pointerId, x: event.clientX, y: event.clientY, moved: false};
  canvas.setPointerCapture(event.pointerId);
});
canvas.addEventListener("pointermove", event => {
  if (!drag || drag.id !== event.pointerId) return;
  const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
  if (!drag.moved && Math.hypot(dx,dy) < 5) return;
  drag.moved = true;
  drag.x = event.clientX; drag.y = event.clientY;
  if (drag.item?.links) {
    drag.item.x += dx/zoom; drag.item.y += dy/zoom;
    positionGraph();
  } else {
    panX += dx; panY += dy;
    view();
  }
});
canvas.addEventListener("pointerup", event => {
  if (drag?.id !== event.pointerId) return;
  if (drag.item && !drag.moved) select(drag.item);
  drag = null;
});
canvas.addEventListener("pointercancel", () => drag = null);
$("zoom-out").onclick = () => zoomAt(1/1.2);
$("zoom-in").onclick = () => zoomAt(1.2);
$("fit-view").onclick = fit;
$("weights").onchange = () => canvas.classList.toggle("hide-weights", !$("weights").checked);
$("guide").onclick = () => $("instructions").showModal();

function allowed(edge) { return edge.a.included && edge.b.included && !edge.blocked; }
function requiredEdges() { return path.slice(1).map((node, i) => node.links.get(path[i])); }

function changed() {
  result = null;
  error("");
  notice("");
  render();
}

function select(item) {
  if (busy) return;
  if (editing) {
    if (path.includes(item) || requiredEdges().includes(item)) {
      return notice("This is part of the required path. Undo or clear the path first.");
    }
    if (item.links) {
      item.included = !item.included;
    } else if (allowed(item)) {
      item.blocked = true;
    } else {
      item.a.included = item.b.included = true;
      item.blocked = false;
    }
    return changed();
  }

  const isNode = Boolean(item.links);
  if (!(isNode ? item.included : allowed(item))) return notice("Restore this in Edit subgraph first.");
  const first = path[0], last = path.at(-1);
  let next;
  if (!path.length) {
    next = isNode ? [item] : [item.a, item.b];
  } else {
    const options = isNode ? [item] : [item.a, item.b];
    for (const endpoint of [last, first]) {
      const node = options.find(n => !path.includes(n) && endpoint.links.has(n)
        && allowed(endpoint.links.get(n)) && (isNode || endpoint.links.get(n) === item));
      if (node) {
        next = endpoint === last ? [...path, node] : [node, ...path];
        break;
      }
    }
  }
  if (!next) return notice("Choose an unused neighbor at either end of the path.");
  historySteps.push(path);
  path = next;
  changed();
}

function includeAll() {
  for (const node of nodes.values()) node.included = true;
  for (const edge of edges) edge.blocked = false;
}
$("all").onclick = () => { if (!busy) { includeAll(); changed(); } };
$("only").onclick = () => {
  if (busy) return;
  for (const node of nodes.values()) node.included = path.includes(node);
  editing = true;
  changed();
};
$("draw").onclick = () => { editing = false; render(); };
$("edit").onclick = () => { editing = true; render(); };
$("undo-path").onclick = () => {
  if (historySteps.length && !busy) { path = historySteps.pop(); changed(); }
};
$("clear-path").onclick = () => {
  if (busy) return;
  path = [];
  historySteps.length = 0;
  changed();
};
$("reset-all").onclick = () => {
  if (busy || !nodes.size) return;
  includeAll();
  editing = false;
  path = [];
  historySteps.length = 0;
  $("weights").checked = true;
  canvas.classList.remove("hide-weights");
  layout();
  changed();
};

function render() {
  const required = new Set(requiredEdges());
  const locked = new Set(path);
  const neighbors = new Set();
  const tree = new Set(result?.edges.map(e => nodes.get(e.source).links.get(nodes.get(e.target))));
  if (!editing && path.length && !result) {
    for (const end of [path[0], path.at(-1)]) {
      for (const [node, edge] of end.links) if (!locked.has(node) && allowed(edge)) neighbors.add(node);
    }
  }
  let nodeCount = 0, edgeCount = 0;
  for (const node of nodes.values()) {
    if (node.included) nodeCount++;
    let state = "";
    if (!node.included) state = "excluded";
    else if (locked.has(node)) state = "required" + (node === path[0] || node === path.at(-1) ? " end" : "");
    else if (result) state = "added";
    else if (neighbors.has(node)) state = "neighbor";
    node.group.setAttribute("class", "node " + state);
    node.group.setAttribute("aria-pressed", editing ? node.included : locked.has(node));
  }
  for (const edge of edges) {
    if (allowed(edge)) edgeCount++;
    let state = "";
    if (!allowed(edge)) state = "excluded";
    else if (required.has(edge)) state = "required";
    else if (result) state = tree.has(edge) ? "added" : "muted";
    edge.group.setAttribute("class", "edge " + state);
    edge.group.setAttribute("aria-pressed", editing ? allowed(edge) : required.has(edge));
  }
  $("draw").setAttribute("aria-pressed", !editing);
  $("edit").setAttribute("aria-pressed", editing);
  const fullGraph = nodeCount === nodes.size && edgeCount === edges.length;
  $("hint").textContent = !nodeCount ? "Include at least one node to generate a tree."
    : result && !path.length ? "Green shows the minimum spanning tree for the included nodes."
    : result ? "Purple edges are required. Green edges complete the tree."
    : !path.length ? "Generate the MST for " + (fullGraph ? "the full graph" : "the included nodes") + " or draw a path to lock its edges."
    : path.length === 1 ? "Choose a connected node or clear the path to generate an MST."
    : editing ? "Your path stays locked while you edit the subgraph."
    : path.length && !neighbors.size ? "No more neighbors are available. Undo a step or edit the subgraph."
    : "Choose a highlighted neighbor to extend either end of the path.";
  $("scope-hint").textContent = editing
    ? "Click nodes or edges to exclude or restore them. Dashed items are excluded."
    : "Switch to Edit subgraph to include or exclude nodes and edges.";
  $("scope-hint").hidden = Boolean(result);
  $("only").hidden = Boolean(result);
  $("empty").hidden = path.length > 0 || Boolean(result);
  $("path").hidden = !path.length;
  $("path").replaceChildren();
  path.forEach((node,i) => {
    if (i) part($("path"), "span", node.links.get(path[i-1]).weight, "join");
    part($("path"), "span", node.key, "step");
  });
  $("length").textContent = required.size + (required.size === 1 ? " edge" : " edges");
  $("weight").textContent = [...required].reduce((sum,e) => sum+e.weight, 0);
  $("node-count").textContent = nodeCount;
  part($("node-count"), "small", "/ " + nodes.size);
  $("edge-count").textContent = edgeCount;
  part($("edge-count"), "small", "/ " + edges.length);
  $("undo-path").disabled = $("clear-path").disabled = busy || !path.length;
  $("only").disabled = busy || !required.size || nodeCount === path.length;
  $("all").disabled = busy || fullGraph;
  $("generate").disabled = busy || nodeCount === 0 || path.length === 1;
  $("generate").querySelector("span").textContent = busy ? "Computing…" : result ? "Back to selection" : "Generate MST";
  $("result").hidden = !result;
  if (result) {
    $("total").textContent = result.total_weight;
    const extra = result.edges.length - required.size;
    const edgeSummary = required.size ? required.size + " required + " + extra + " added"
      : extra + (extra === 1 ? " edge" : " edges");
    $("breakdown").textContent = edgeSummary + " · " + nodeCount + (nodeCount === 1 ? " node" : " nodes");
    $("edge-list").replaceChildren();
    for (const e of result.edges) {
      const row = part($("edge-list"), "div", "", "row");
      const isPath = required.has(nodes.get(e.source).links.get(nodes.get(e.target)));
      part(row, "i", "", isPath ? "violet" : "green");
      part(row, "span", e.source + " — " + e.target);
      part(row, "strong", e.weight);
    }
  }
}

$("generate").onclick = async () => {
  if (result) return changed();
  busy = true;
  error("");
  render();
  const selection = {
    nodes: [...nodes.values()].filter(n => n.included).map(n => n.key),
    path: path.map(n => n.key),
    excluded_edges: edges.filter(e => e.blocked).map(e => [e.a.key, e.b.key])
  };
  try {
    const response = await fetch("/api/mst", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(selection)
    });
    const data = await response.json();
    if (!response.ok) error(data.error);
    else result = data;
  } catch {
    error("Could not reach the solver. Check that graph_ui.py is running.");
  } finally {
    busy = false;
    render();
    const panel = document.querySelector("aside");
    if (result && panel.scrollHeight > panel.clientHeight) panel.scrollTop = panel.scrollHeight;
  }
};

$("download").onclick = () => {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], {type:"application/json"}));
  link.download = result.path.length ? "constrained_mst.json" : "minimum_tree.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};

async function start() {
  try {
    const response = await fetch("/api/graph");
    if (!response.ok) throw new Error("Could not load the graph.");
    buildGraph(await response.json());
    new ResizeObserver(fit).observe(canvas);
  } catch (err) {
    error("Unable to load the graph. " + err.message);
  }
}
start();
