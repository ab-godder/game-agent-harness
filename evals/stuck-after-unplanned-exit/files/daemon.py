"""Player daemon: turns the bridge's raw state into observations and runs commands."""

def detect_screen(raw):
    if raw.get("board"):
        return "level"
    if raw.get("menu") == "main":
        return "main_menu"
    if raw.get("menu") == "pause":
        return "pause"
    if raw.get("results"):
        return "results"
    raise ValueError(f"unknown screen: {sorted(raw)}")

def look(bridge):
    raw = bridge.scan()
    screen = detect_screen(raw)
    obs = {"screen": screen}
    if screen == "level":
        obs.update(level=raw["level"], clock=raw["clock"], gold=raw["gold"], units=raw["units"],
                   buttons=["Pause"])
    elif screen == "pause":
        obs["buttons"] = ["Resume", "Restart", "Main Menu"]
    elif screen == "main_menu":
        obs["buttons"] = ["Play", "Options", "Quit"]
    elif screen == "results":
        obs.update(result=raw["results"], buttons=["Next", "Main Menu"])
    return obs

def press(bridge, label):
    obs = look(bridge)
    if label not in obs.get("buttons", []):
        return {"ok": False, "error": f"no button '{label}' here"}
    bridge.click_label(label)
    return {"ok": True}
