"""Process helpers shared by the scripts: start a command in its own group, check whether a
process is alive, and stop a whole group, on POSIX and Windows alike."""
import os
import signal
import subprocess

WINDOWS = os.name == "nt"


def start(cmd, shell=False, **kw):
    """Popen in a new session (POSIX) or process group (Windows), stdin closed, so stopping it
    stops what it started and it can never block waiting for input."""
    if WINDOWS:
        kw["creationflags"] = kw.get("creationflags", 0) | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    return subprocess.Popen(cmd, shell=shell, stdin=subprocess.DEVNULL, **kw)


def alive(pid):
    """True while the process exists. (On Windows os.kill(pid, 0) would kill it, so it isn't used.)"""
    if WINDOWS:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return k.GetLastError() == 5  # access denied: it exists
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def stop_group(pid, hard=True):
    """Stop a process started by start() and everything it started."""
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/PID", str(pid), "/T"] + (["/F"] if hard else []),
                           capture_output=True)
        else:
            sig = signal.SIGKILL if hard else signal.SIGTERM
            try:
                os.killpg(pid, sig)
            except ProcessLookupError:  # not a group leader (a process we didn't start): just it
                os.kill(pid, sig)
    except OSError:
        pass
