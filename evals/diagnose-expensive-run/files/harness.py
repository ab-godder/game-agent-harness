import json, time, datetime
import anthropic

client = anthropic.Anthropic()
RULES = open("PLAYER.md").read()
TOOLS = json.load(open("tools.json"))

def system_prompt(state):
    return f"{RULES}\n\nCurrent time: {datetime.datetime.now().isoformat()}\nCurrent level: {state['level']}"

def request(messages, state, effort):
    return client.beta.messages.create(
        model="claude-opus-5-5", max_tokens=4000,
        system=[{"type": "text", "text": system_prompt(state), "cache_control": {"type": "ephemeral"}}],
        tools=TOOLS, messages=messages,
        thinking={"type": "adaptive"}, output_config={"effort": effort},
        context_management={"edits": [{"type": "clear_tool_uses_20250919",
                                       "trigger": {"type": "input_tokens", "value": 30000}}]},
        betas=["context-management-2025-06-27"])

def play(game, log):
    messages = [{"role": "user", "content": "Play. Read your notes first."}]
    while True:
        state = game.state()
        effort = "high" if state.get("boss") else "medium"   # think harder on boss levels
        r = request(messages, state, effort)
        log.write(json.dumps({"t": time.time(), "input": r.usage.input_tokens, "output": r.usage.output_tokens,
                              "cache_read": r.usage.cache_read_input_tokens,
                              "cache_write": r.usage.cache_creation_input_tokens}) + "\n")
        if r.usage.input_tokens > 150000:      # context nearly full: hand off to a fresh player
            return "handoff"
        messages.append({"role": "assistant", "content": r.content})
        calls = [b for b in r.content if b.type == "tool_use"]
        if not calls:
            messages.append({"role": "user", "content": "Keep playing."})
            continue
        messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c.id, "content": json.dumps(game.run(c.name, c.input))} for c in calls]})
