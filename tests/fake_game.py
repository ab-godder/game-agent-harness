"""A stand-in for a game, for the tests: a background process that advances a clock file.

    fake_game.py step DIR MODE    start a "game" in the background, then behave per MODE:
                                  ok, freeze (clock stops), crash (game exits),
                                  bridge (bridge dies), fail (step exits 1)
    fake_game.py alive DIR        exit 0 while the game runs
    fake_game.py clock DIR        print the clock
    fake_game.py bridge DIR       exit 0 while the bridge answers
"""
import os
import subprocess
import sys
import time


def game(d, run_id, freeze):
    i = 0
    while os.path.exists(os.path.join(d, "running")) and open(os.path.join(d, "runid")).read() == run_id:
        if not (freeze and i >= 3):
            i += 1
            open(os.path.join(d, "clock"), "w").write(str(i))
        time.sleep(0.3)


def main():
    cmd, d = sys.argv[1], sys.argv[2]
    p = lambda name: os.path.join(d, name)
    if cmd == "game":
        game(d, sys.argv[3], sys.argv[4] == "1")
    elif cmd == "step":
        mode = sys.argv[3]
        run_id = str(time.time())
        open(p("runid"), "w").write(run_id)
        open(p("clock"), "w").write("0")
        if os.path.exists(p("bridge_dead")):
            os.remove(p("bridge_dead"))
        # The game outlives the step and inherits its stdout, like a real launch.
        subprocess.Popen([sys.executable, __file__, "game", d, run_id, "1" if mode == "freeze" else "0"])
        time.sleep(2)
        if mode == "crash":
            os.remove(p("running"))
        elif mode == "bridge":
            open(p("bridge_dead"), "w").write("")
        elif mode == "fail":
            print("level exit refused")
            sys.exit(1)
        time.sleep(1.5)
        print("step done")
    elif cmd == "alive":
        sys.exit(0 if os.path.exists(p("running")) else 1)
    elif cmd == "clock":
        print(open(p("clock")).read())
    elif cmd == "bridge":
        sys.exit(1 if os.path.exists(p("bridge_dead")) else 0)


if __name__ == "__main__":
    main()
