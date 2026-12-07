"""Scratch-style blocks for events: the same event graph, shown as a stack of blocks.

A script is a list of blocks. An action block is ``{"kind", "params"}``; an "if" block (a check)
also has ``"yes"`` and ``"no"`` lists. Blocks after an "if" run whichever way it went: in the graph
both ways lead on to them. The two forms convert both ways, so either editor can open any event.
"""

from __future__ import annotations

from modstudio.core.designers import EventElement, node_category

MAX_DEPTH = 40


def _copy_params(node: dict) -> dict:
    return dict(node.get("params", {}))


def script_from_graph(event: EventElement) -> list[dict]:
    """The blocks under the "when" hat. Unconnected nodes are left out (see ``unreachable``)."""
    nexts: dict[tuple[str, str], str] = {}
    for source, port, target in event.links:
        nexts.setdefault((source, port), target)
    nodes = {n["id"]: n for n in event.nodes}

    def spine(node_id: str | None, depth: int = 0) -> list[str]:
        """Node ids at the top level of the sequence that starts at ``node_id``."""
        ids: list[str] = []
        seen = set()
        while node_id and node_id in nodes and node_id not in seen and depth < MAX_DEPTH:
            seen.add(node_id)
            ids.append(node_id)
            if node_category(nodes[node_id]["kind"]) == "condition":
                node_id = join(nexts.get((node_id, "yes")), nexts.get((node_id, "no")), depth + 1)
            else:
                node_id = nexts.get((node_id, "next"))
            depth += 1
        return ids

    def join(yes: str | None, no: str | None, depth: int) -> str | None:
        if not yes or not no:
            return None
        other = set(spine(no, depth))
        return next((i for i in spine(yes, depth) if i in other), None)

    def build(node_id: str | None, stop: str | None, depth: int) -> list[dict]:
        out: list[dict] = []
        for nid in spine(node_id, depth):
            if nid == stop:
                break
            node = nodes[nid]
            block = {"kind": node["kind"], "params": _copy_params(node)}
            if node_category(node["kind"]) == "condition":
                yes, no = nexts.get((nid, "yes")), nexts.get((nid, "no"))
                cont = join(yes, no, depth + 1)
                block["yes"] = build(yes, cont, depth + 1) if depth < MAX_DEPTH else []
                block["no"] = build(no, cont, depth + 1) if depth < MAX_DEPTH else []
            out.append(block)
        return out

    start = event.start()
    return build(nexts.get((start["id"], "next")), None, 0)


def reachable_ids(event: EventElement) -> set[str]:
    targets: dict[str, list[str]] = {}
    for source, _port, target in event.links:
        targets.setdefault(source, []).append(target)
    seen, todo = set(), [event.start()["id"]]
    while todo:
        nid = todo.pop()
        if nid in seen:
            continue
        seen.add(nid)
        todo += targets.get(nid, [])
    return seen


def unreachable(event: EventElement) -> int:
    """How many steps are not connected to the start (the blocks view cannot show them)."""
    return len({n["id"] for n in event.nodes} - reachable_ids(event))


def graph_from_script(script: list[dict]) -> tuple[list[dict], list[list[str]]]:
    """Nodes (with a tidy left-to-right layout) and links for a script."""
    nodes: list[dict] = [{"id": "start", "kind": "trigger", "params": {}, "x": 0, "y": 0}]
    links: list[list[str]] = []
    counter = [0]
    row = [0]

    def new_id() -> str:
        counter[0] += 1
        return f"b{counter[0]}"

    def build(blocks: list[dict], continuation: str | None, column: int) -> str | None:
        """Make nodes for ``blocks`` and return the first one's id (``continuation`` if empty)."""
        first = continuation
        # Lay out top to bottom in reading order, so assign positions before linking backwards.
        placed = []
        for i, block in enumerate(blocks):
            node = {"id": new_id(), "kind": block["kind"], "params": dict(block.get("params", {})),
                    "x": 230 * (column + i), "y": 90 * row[0]}
            placed.append((block, node))
            nodes.append(node)
        for i in range(len(placed) - 1, -1, -1):
            block, node = placed[i]
            if node_category(block["kind"]) == "condition":
                row[0] += 1
                yes = build(block.get("yes", []), first, column + i + 1)
                row[0] += 1
                no = build(block.get("no", []), first, column + i + 1)
                if yes:
                    links.append([node["id"], "yes", yes])
                if no:
                    links.append([node["id"], "no", no])
            elif first:
                links.append([node["id"], "next", first])
            first = node["id"]
        return first

    head = build(script, None, 1)
    if head:
        links.append(["start", "next", head])
    return nodes, links


def to_event(name: str, trigger: str, target: str, script: list[dict]) -> EventElement:
    nodes, links = graph_from_script(script)
    return EventElement(name, "", trigger=trigger, target=target, nodes=nodes, links=links)
