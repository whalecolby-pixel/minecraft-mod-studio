from modstudio.core.designers import EventElement
from modstudio.core.logic_blocks import graph_from_script, script_from_graph, to_event, unreachable

SCRIPT = [
    {"kind": "message", "params": {"text": "hi"}},
    {"kind": "chance", "params": {"percent": 30}, "yes": [
        {"kind": "give", "params": {"item": "ruby", "count": 1}},
        {"kind": "sneaking", "params": {}, "yes": [{"kind": "lightning", "params": {}}], "no": []},
    ], "no": [{"kind": "xp", "params": {"amount": 5}}]},
    {"kind": "sound", "params": {"sound": "minecraft:entity.experience_orb.pickup"}},
]


def body(event):
    return event.java_body("server", "mm", "com.x")


def test_script_round_trips_through_the_graph():
    event = to_event("e", "block_broken", "minecraft:stone", SCRIPT)
    assert event.validate() == []
    assert script_from_graph(event) == SCRIPT
    text = body(event)
    # The sound after the "if" runs both ways.
    assert text.count("playsound") == 3


def test_graph_made_by_hand_becomes_blocks():
    event = EventElement("lucky", "", trigger="block_broken", target="minecraft:dirt", nodes=[
        {"id": "s", "kind": "trigger"},
        {"id": "c", "kind": "chance", "params": {"percent": 30}},
        {"id": "g", "kind": "give", "params": {"item": "ruby", "count": 1}},
        {"id": "m", "kind": "message", "params": {"text": "Lucky!"}},
        {"id": "e", "kind": "effect", "params": {"effect": "minecraft:speed", "seconds": 5, "level": 2}},
        {"id": "x", "kind": "lightning", "params": {}},
    ], links=[["s", "next", "c"], ["c", "yes", "g"], ["g", "next", "m"], ["c", "no", "e"]])
    script = script_from_graph(event)
    assert [b["kind"] for b in script] == ["chance"]
    assert [b["kind"] for b in script[0]["yes"]] == ["give", "message"]
    assert unreachable(event) == 1
    nodes, links = graph_from_script(script)
    again = EventElement("lucky", "", trigger="block_broken", target="minecraft:dirt", nodes=nodes, links=links)
    assert body(again) == body(event)


def test_empty_script():
    nodes, links = graph_from_script([])
    assert len(nodes) == 1 and links == []
