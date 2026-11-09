"""Claude plays Dungeon Keeper-like 'Burrow' through bridge.py. Run: python harness.py [--dry-run]"""
import json, sys, time
import anthropic
from bridge import Bridge
from stub import StubClient

CFG = json.load(open("config.json"))
RULES = open("PLAYER.md").read()
TOOLS = [
    {"name": "look", "description": "The whole screen: map, units, resources, messages.",
     "input_schema": {"type": "object", "properties": {"thought": {"type": "string"}}, "required": ["thought"]}},
    {"name": "build", "description": "Build a room or trap at a tile.",
     "input_schema": {"type": "object", "properties": {"thought": {"type": "string"}, "kind": {"type": "string"},
                      "x": {"type": "integer"}, "y": {"type": "integer"}}, "required": ["thought", "kind", "x", "y"]}},
    {"name": "dig", "description": "Mark a tile for digging.",
     "input_schema": {"type": "object", "properties": {"thought": {"type": "string"}, "x": {"type": "integer"},
                      "y": {"type": "integer"}}, "required": ["thought", "x", "y"]}},
    {"name": "wait", "description": "Let game time pass (centiseconds), then return.",
     "input_schema": {"type": "object", "properties": {"thought": {"type": "string"}, "cs": {"type": "integer"}},
                      "required": ["thought", "cs"]}},
    {"name": "press", "description": "Click a button by label.",
     "input_schema": {"type": "object", "properties": {"thought": {"type": "string"}, "label": {"type": "string"}},
                      "required": ["thought", "label"]}},
]

def main():
    dry = "--dry-run" in sys.argv
    client = StubClient() if dry else anthropic.Anthropic()
    game = Bridge()
    log = open("runs/events.jsonl", "a"); usage = open("runs/usage.jsonl", "a")
    messages = [{"role": "user", "content": "Start by reading the screen, then play."}]
    player = 1
    while True:
        r = client.beta.messages.create(
            model=CFG["model"], max_tokens=8000,
            system=[{"type": "text", "text": RULES, "cache_control": {"type": "ephemeral"}}],
            tools=TOOLS, messages=messages,
            thinking={"type": "adaptive", "display": "summarized"}, output_config={"effort": CFG["effort"]},
            context_management={"edits": [{"type": "clear_tool_uses_20250919",
                                           "trigger": {"type": "input_tokens", "value": 100000},
                                           "clear_at_least": {"type": "input_tokens", "value": 40000}}]},
            betas=["context-management-2025-06-27"])
        usage.write(json.dumps({"t": time.time(), "player": player, "input": r.usage.input_tokens,
                                "output": r.usage.output_tokens}) + "\n"); usage.flush()
        messages.append({"role": "assistant", "content": r.content})
        calls = [b for b in r.content if b.type == "tool_use"]
        if r.usage.input_tokens > CFG["handoff_tokens"]:
            messages = [{"role": "user", "content": "You are a new player. Read the screen, then play."}]
            player += 1
            continue
        if not calls:
            messages.append({"role": "user", "content": "Keep playing."})
            continue
        results = []
        for c in calls:
            out = game.run(c.name, c.input)
            log.write(json.dumps({"epoch": time.time(), "kind": "action", "cmd": c.name, "args": c.input,
                                  "result": out}) + "\n"); log.flush()
            results.append({"type": "tool_result", "tool_use_id": c.id, "content": json.dumps(out)})
        messages.append({"role": "user", "content": results})

if __name__ == "__main__":
    main()
