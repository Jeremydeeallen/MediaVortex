# see worker-deploy-baremetal.ST7 -- one zero-parameter release: the farm server, then every Enabled worker, always under the repo venv's interpreter (children inherit sys.executable)
import os
import subprocess
import sys
from pathlib import Path

Root = Path(__file__).resolve().parent.parent
VenvPython = Root / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
Steps = ("deploy-server.py", "deploy-fleet.py")


# see worker-deploy-baremetal.ST7
def _Git(*Args) -> str:
    return subprocess.run(["git", *Args], cwd=Root, capture_output=True, text=True, check=True).stdout.strip()


# see worker-deploy-baremetal.ST7 -- refuse before anything ships, so the server and the workers never end on different shas
def _Preflight() -> str:
    Dirty = _Git("status", "--porcelain")
    if Dirty:
        raise SystemExit("ERROR: working tree is dirty; commit or remove these before releasing:\n" + Dirty)
    _Git("fetch", "-q", "origin", "main")
    Head, Remote = _Git("rev-parse", "HEAD"), _Git("rev-parse", "origin/main")
    if Head != Remote:
        raise SystemExit(f"ERROR: HEAD {Head[:8]} is not origin/main {Remote[:8]}; push or pull first")
    return Head


# see worker-deploy-baremetal.ST7
def Main() -> int:
    if not VenvPython.exists():
        print(f"ERROR: {VenvPython} missing; create it: py -m venv venv, then venv's pip install -r requirements.txt")
        return 2
    if Path(sys.executable).resolve() != VenvPython.resolve():
        return subprocess.run([str(VenvPython), "-u", str(Path(__file__).resolve())], cwd=Root).returncode
    Sha = _Preflight()
    for Step in Steps:
        print(f"== release {Sha[:8]}: {Step} ({sys.executable}) ==", flush=True)
        Rc = subprocess.run([sys.executable, "-u", str(Root / "deploy" / Step)], cwd=Root).returncode
        if Rc != 0:
            print(f"== RELEASE STOPPED: {Step} exited {Rc} ==")
            return Rc
    print(f"== RELEASE OK: server + fleet on {Sha[:8]} ==")
    return 0


if __name__ == "__main__":
    raise SystemExit(Main())
