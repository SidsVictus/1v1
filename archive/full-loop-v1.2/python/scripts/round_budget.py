"""Round/streak counter kept outside the project.
Usage: init --rounds N --streak M | record NEW_FAILURES | extend N | ack | status

checkpoint=true means: stop and ask the user whether to continue, then run `ack`.
Checkpoints fall at 50% and 80% of the round cap, and only when the cap is 4 or more rounds.

pause=true means: the round cap is reached and the last round still found failures. The loop stops where it is, with
everything saved, and the user decides: `extend N` adds N rounds and the loop goes on, or the run is finished as it
stands. The cap is the only limit on what a run costs, so only the user moves it (2026-11-26: a run hit its cap with 11
tests still failing and went straight to a final NOT GREEN; the user was never asked).
"""
import json, sys
from common import *

F = STATE / "budget.json"


def load(): return json.loads(F.read_text(encoding="utf-8"))


def due(s):
    if s["rounds"] < 4: return None
    frac = s["round"] / s["rounds"]
    for cp, at in (("cp80", 0.8), ("cp50", 0.5)):
        if frac >= at and not s.get(cp): return cp
    return None


def out(s):
    by_streak = s["zero_streak"] >= s["streak"]
    at_cap = s["round"] >= s["rounds"]
    pause = at_cap and not by_streak and s.get("last_new", 0) > 0  # cap reached with failures still open: the user decides
    stop = (at_cap or by_streak) and not pause
    reason = "streak" if by_streak else ("rounds" if at_cap else "")
    print(json.dumps({**s, "stop": stop, "pause": pause, "reason": reason, "checkpoint": (due(s) is not None) and not stop and not pause}))
    if pause:
        print(f"NEXT: the round cap ({s['rounds']}) is reached and the last round found {s['last_new']} new failure(s). Do not run "
              "finish. Save the status to .1v1/report.md, show it to the user and ask: add rounds, or finish as it stands. "
              "Add: round_budget.py extend <N>, then guard.py start builder <the open BLOCKING test IDs>. Finish: Step 6.")


a = sys.argv[1:] or ["status"]
if a[0] == "init":
    STATE.mkdir(parents=True, exist_ok=True)
    s = {"rounds": int(a[a.index("--rounds") + 1]), "streak": int(a[a.index("--streak") + 1]), "round": 0, "zero_streak": 0}
    F.write_text(json.dumps(s)); out(s)
elif a[0] == "record":
    s = load()
    if s["round"] >= s["rounds"]: print("REFUSED: round cap reached (the user may add rounds: round_budget.py extend <N>)"); sys.exit(1)
    s["round"] += 1
    s["last_new"] = int(a[1])
    s["zero_streak"] = s["zero_streak"] + 1 if int(a[1]) == 0 else 0
    F.write_text(json.dumps(s)); out(s)
elif a[0] == "extend":
    s = load()
    n = int(a[1]) if len(a) > 1 and a[1].isdigit() else 0
    if not 1 <= n <= 20: print("usage: round_budget.py extend <N>  (1 to 20 more rounds, as the user chose)"); sys.exit(2)
    s["rounds"] += n
    s["extended"] = s.get("extended", 0) + n
    while (cp := due(s)): s[cp] = True  # the user has just been asked: no checkpoint question for rounds already run
    F.write_text(json.dumps(s)); out(s)
elif a[0] == "ack":
    s = load()
    cp = due(s)
    if cp: s[cp] = True
    if cp == "cp80": s["cp50"] = True
    F.write_text(json.dumps(s)); out(s)
elif a[0] == "status": out(load())
else: print(__doc__); sys.exit(2)
