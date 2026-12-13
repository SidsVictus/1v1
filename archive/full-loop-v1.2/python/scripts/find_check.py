"""Find (or create) the one-command check. Usage: find_check.py [--create]

--create writes ./verify, a Python script (works on Windows and Unix): pytest, then mypy, then ruff, skipping
.1v1/. Run it as `python verify`. "No tests collected" is a failure, not a pass: a greenfield project needs
seed tests (SKILL.md Step 3) before anything can be green.
"""
import importlib.util, re, stat, sys
from common import *

VERIFY = PACK.verify_script(MARK)  # the pack's check script (Python: pytest with a JUnit proof, mypy, ruff)


def run_cmd_for(p):
    head = p.read_text(encoding="utf-8", errors="replace")[:200]
    if "python" in head.splitlines()[0] if head else False: return "python verify"
    return "bash ./verify"


def find():
    if (ROOT / "verify").exists(): return run_cmd_for(ROOT / "verify")
    mk = ROOT / "Makefile"
    if mk.exists():
        for t in ("check", "test", "verify"):
            if re.search(rf"^{t}:", mk.read_text(encoding="utf-8"), re.M): return f"make {t}"
    return PACK.find_check(ROOT)


def create():
    missing = [m for m in PACK.REQUIRED_TOOLS if importlib.util.find_spec(m) is None]
    if missing: print("MISSING TOOLS (ask user to install): " + ", ".join(missing)); return None
    p = ROOT / "verify"
    p.write_text(VERIFY, encoding="utf-8")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return "python verify"


if __name__ == "__main__":
    c = find()
    if not c and "--create" in sys.argv: c = create()
    if not c: print("NO CHECK COMMAND"); sys.exit(1)
    print(c)
