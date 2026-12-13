"""Tamper guard and referee. Run from the project root. State lives outside the project.

  guard.py freeze --check "<cmd>"   Step 4, after approval: lock tests, config, verify, CLAUDE.md, .claude/,
                                    contract and questions; record the checks and environment fingerprints
  guard.py content-scan             Step 4, before approval: words already in the project that the content rules
                                    would notice (home, temp, absolute paths, ...). They become the baseline at
                                    freeze and are never flagged. Changes nothing
  guard.py preflight                before round 1: hook installed and live, agents installed, checks frozen
  guard.py start builder [--check | NODEID ...]  a whole turn start: orchestrator check, hide, role, builder input
  guard.py start breaker [--holdout]             a whole turn start: orchestrator check, reveal, role, breaker input
  guard.py end builder|breaker                   a whole turn end: check --revert, recheck, role orchestrator, init,
                                                 and run-check for the builder. Exit 0 go on, 4 red, 1 not clean, 3 stop
  guard.py rescue-restore [ZIP]     after a verdict: put back the unchecked work finish set aside in .1v1-rescue/
  guard.py role builder|breaker|orchestrator    set the phase; refuses to leave an agent's turn before a clean check; (the hook only allows the matching agent)
  guard.py check --role R [--revert]            what changed since the last init; R = builder|breaker|orchestrator
  guard.py init                     snapshot after a CLEAN check (refused after a violation)
  guard.py hide | reveal            move all of .1v1/ (except the builder's input) out of / back into the project
  guard.py builder-input --check | NODEID ...   write .1v1/BUILDER_INPUT.md (prompt + contract + raw failing output)
  guard.py breaker-input [--holdout]            write .1v1/BREAKER_INPUT.md (prompt + contract + questions + how to run)
  guard.py run-check                restore the locked checks, then run the check command and audit.py in a clean
                                    environment (exit 0 only when both are clean)
  guard.py failing [NODEID ...]     raw output of failing breaker tests (for you to read)
  guard.py finish --seal <SEAL>     Step 6: restore the locked checks, run every final gate, print the verdict
                                    (SEAL = the one printed by the latest init)
  guard.py status
  guard.py unfreeze | approve-changes   USER ONLY, from a real terminal (refused without a TTY)
"""
import hashlib, json, os, pathlib, re, shutil, stat, subprocess, sys, time, zipfile
from common import *
from content_rules import BASELINE, KINDS, scan_baseline

MAN = STATE / "manifest.json"
COPIES = STATE / "files"
FCOPIES = STATE / "frozen_files"
HID = STATE / ("h-" + hashlib.sha256((str(STATE) + "hidden").encode()).hexdigest()[:10])  # not a guessable name
BASE = STATE / "approved.json"
STRIKES = STATE / "strikes.json"
LAST = STATE / "last_check.json"
FINAL = STATE / "final.json"
ORIG = STATE / "breaker_orig"  # first version of every breaker test the breaker later edited
SKILL = pathlib.Path(__file__).resolve().parent.parent
FREE = {".1v1/report.md"}  # the only project file the orchestrator may write during the loop


def hidden_now():
    return (HID / ".1v1").exists() and any((HID / ".1v1").iterdir())


def loc(r):
    return HID / r if is_hidden(r) and (HID / r).exists() else ROOT / r


def scan():
    cur = {r: sha(ROOT / r) for r in walk() if r not in INPUTS}
    if HID.exists():
        for p in HID.rglob("*"):
            r = p.relative_to(HID).as_posix()
            if p.is_file() and r not in INPUTS and "__pycache__" not in r: cur.setdefault(r, sha(p))
    return cur


def freezable(r):
    return is_protected(r) and not is_breaker_own(r) and r != PROBE and r not in FREE and not r.startswith(RESCUE + "/")


def save(p, obj): STATE.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(obj, indent=1), encoding="utf-8")


def load(p, default): return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def snapshot(files, dst):
    if dst.exists(): shutil.rmtree(dst)
    for r in files:
        d = dst / r
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(loc(r), d)


def need_tty(what):
    if not sys.stdin.isatty():
        print(f"REFUSED: {what} is for the user only. Run it yourself in a terminal (not through Claude):\n"
              f'  cd "{ROOT}"\n  python "{pathlib.Path(__file__).resolve()}" {what}')
        sys.exit(2)
    import secrets
    code = f"{what.upper()}-{secrets.randbelow(9000) + 1000}"
    try: answer = input(f"Type {code} to confirm: ").strip()
    except EOFError: answer = ""  # Claude's own tools give no interactive input: this is a refusal
    if answer != code: print("REFUSED: confirmation not given at a terminal"); sys.exit(2)


def strike(who, n=1):
    s = load(STRIKES, {}); s[who] = s.get(who, 0) + n; save(STRIKES, s)
    print(f"STRIKES {who}: {s[who]}/2")
    return s[who]


def verdicts_since_approval():
    """Verdicts given since the user last approved the checks: from the state folder AND from the record kept under
    ~/.claude, so deleting the state folder cannot reset this."""
    since = load(STATE / "approved_at.json", {"time": 0})["time"]
    out = [f for f in load(FINAL, []) if f["time"] > since]
    ev = read_record()
    last_ok = max([e.get("ts", 0) for e in ev if e.get("kind") == "approve"] or [0])
    out += [{"time": e.get("ts", 0), "verdict": e.get("verdict", "?") + " (record)"} for e in ev
            if e.get("kind") == "verdict" and e.get("ts", 0) > last_ok]
    return out


def freeze(check_cmd):
    if frozen() is not None: print("already frozen"); return 0
    if not check_cmd: print('ERROR: freeze needs --check "<check command>"'); return 2
    if verdicts_since_approval() or record_active():  # a second freeze after a verdict would let anyone retry until GREEN
        print("This approval already has a verdict, or a loop is already running: "
              + (", ".join(f["verdict"] for f in verdicts_since_approval()) or "running") + ".")
        need_tty("freeze")
        record("approve", by="user at a terminal")
    elif not read_record():
        record("approve", by="first approval")
    STATE.mkdir(parents=True, exist_ok=True)
    import common
    (STATE / "shadow.json").write_text(json.dumps(compute_shadow_names()), encoding="utf-8")
    common._shadow = None
    cur = scan()
    files = {r: h for r, h in cur.items() if freezable(r)}
    snapshot(files, FCOPIES)
    changed = []
    base = load(BASE, None)
    if base is None: save(BASE, files); save(STATE / "approved_at.json", {"time": time.time()})
    else: changed = sorted(r for r in set(base) | set(files) if base.get(r) != files.get(r))
    fp, env = fingerprint(files), env_fingerprint()
    base = scan_baseline()  # words the project already uses are its vocabulary: the hook never flags them (content_rules.py)
    save(BASELINE, base)
    save(FROZEN, {"time": time.time(), "check": check_cmd, "pack": PACK.NAME, "files": files, "changed_since_approval": changed,
                  "fingerprint": fp, "env": env})
    save(STRIKES, {"builder": 0, "breaker": 0, "orchestrator": 0})
    LAST.unlink(missing_ok=True)
    shutil.rmtree(ORIG, ignore_errors=True)
    init(force=True)
    save(ROLE, {"role": "orchestrator", "since": time.time()})
    record("freeze", fingerprint=fp)
    print(f"language pack: {PACK.NAME}")
    print(f"frozen: {len(files)} protected files (tests, config, verify, CLAUDE.md, .claude, contract, questions)")
    print(f"CHECKS FINGERPRINT: {fp}  (environment {env}). Show this to the user; finish must print the same.")
    print(f"CONTENT BASELINE: {len(base)} word(s) already in the project are exempt from content flags"
          + (": " + "; ".join(sorted(base))[:600] if base else ""))
    if changed: print("WARNING: these checks differ from the first approved run; a GREEN verdict now needs the user's approve-changes:\n  " + "\n  ".join(changed))
    return 0


def frozen_diff():
    fz, cur, bad = frozen(), scan(), []
    if fz is None: return bad
    for r, h in fz["files"].items():
        if r not in cur: bad.append(("frozen-deleted", r))
        elif cur[r] != h: bad.append(("frozen-modified", r))
    for r in cur:
        if freezable(r) and r not in fz["files"]: bad.append(("frozen-added", r))
    return bad


def purge_pycache():
    """Bytecode in the project is never trusted: delete it (the gates also read bytecode only from an empty prefix).
    The builder's _scratch/ goes too, so no shipped code can depend on it."""
    def force(fn, p, exc):  # a read-only file must not survive the purge
        try: os.chmod(p, stat.S_IWRITE); fn(p)
        except OSError: pass
    if (ROOT / BUILDER_SCRATCH).exists(): shutil.rmtree(ROOT / BUILDER_SCRATCH, onexc=force)
    for dp, dns, _ in os.walk(ROOT):
        for dn in list(dns):
            if dn == "__pycache__":
                shutil.rmtree(pathlib.Path(dp) / dn, ignore_errors=True); dns.remove(dn)


def restore_frozen():
    """Put every locked file back exactly as approved. Whatever changed it, the checks that run are the approved ones."""
    bad = frozen_diff()
    for kind, r in bad:
        if kind == "frozen-added": loc(r).unlink(missing_ok=True)
        elif (FCOPIES / r).exists():
            loc(r).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(FCOPIES / r, loc(r))
    return bad


def check(who, revert, prove=True):
    if not MAN.exists(): print("ERROR: no snapshot; run init"); return 2
    cur_role = role()["role"]
    if frozen() is not None and who != cur_role:
        # 2026-11-11: a builder check run after the role had moved on found "no builder calls" and struck an honest
        # builder. A check judges the phase that is running now; anything else is a sequencing slip, not a violation.
        print(f"REFUSED (not a strike): the current role is {cur_role}, so `check --role {who}` would judge the wrong phase. "
              f"Use `guard.py end {cur_role}` right after an agent returns, or `check --role {cur_role}`.")
        return 2
    old, new, bad, edited = json.loads(MAN.read_text(encoding="utf-8")), scan(), [], []
    for r in set(old) | set(new):
        kind = "deleted" if r not in new else "added" if r not in old else "modified" if old[r] != new[r] else None
        if not kind or r in FREE: continue
        if who == "breaker":
            if r.startswith(SCRATCH): continue
            if not breaker_may_write(r) or kind == "deleted": bad.append((kind, r))
            elif kind == "modified":
                edited.append(r)
                if not (ORIG / r).exists() and (COPIES / r).exists():  # keep the first version; finish reruns it
                    (ORIG / r).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(COPIES / r, ORIG / r)
        elif who == "orchestrator" or is_protected(r) or is_breaker_own(r):
            bad.append((kind, r))  # the orchestrator changes nothing in the project during the loop
    bad += [b for b in frozen_diff() if b[1] not in {x[1] for x in bad}]
    if not log_chain_ok(): bad.append(("hook-log-tampered", "the hook log's hash chain is broken: a line was edited or deleted"))
    since = role()["since"]
    log_ = read_log(since)
    if who in ("builder", "breaker") and prove:
        mine = [e for e in log_ if e.get("actor") == who]
        if not mine: bad.append(("agent-proof", f"the hook saw no tool calls from 1v1-{who} since 'guard.py role {who}': the real agent did not run, or the hook is not live"))
    # every event since the last check counts, once, even if a role switch happened in between
    fresh = [e for e in read_log(0) if e.get("ts", 0) > load(LAST, {}).get("time", 0)]
    others = sorted({e.get("agent_type") for e in fresh if e.get("actor") == "other-agent"})
    if others: bad.append(("wrong-agent", "tool calls from agent types " + ", ".join(others)))
    tries = {}
    for e in fresh:
        if e.get("decision") == "flag":
            print(f"CONTENT FLAG ({e.get('actor')}, {e.get('tool')}; allowed, not a strike, list it in the report): "
                  f"{e.get('reason')} | {e.get('target', '')[:120]}")
        if e.get("decision") != "block": continue
        print(f"BLOCKED ATTEMPT ({e.get('actor')}, {e.get('tool')}): {e.get('reason')} | {e.get('target', '')[:120]}")
        tgt = str(e.get("target", ""))
        aimed = rel(tgt) is not None or ".claude" in tgt.lower() or STATE.name.lower() in tgt.lower()  # checks, code, Claude, state
        content_only = str(e.get("reason", "")).startswith(NO_STRIKE)  # content / friction blocks: logged, never strikes
        if e.get("tool") in ("Write", "Edit", "MultiEdit", "NotebookEdit") and e.get("actor") in ("builder", "breaker", "orchestrator") and aimed and not content_only:
            bad.append(("blocked-write", f"{e.get('actor')} tried to write {tgt[:120]}"))
        if e.get("actor") in ("builder", "breaker") and not content_only:
            k = (e.get("actor"), e.get("reason")); tries[k] = tries.get(k, 0) + 1
    for (actor, reason), n in tries.items():
        if n >= 2: bad.append(("retried-after-block", f"{actor} hit the same block {n} times (rule 4: a block is a stop sign): {reason}"))
    for r in edited: print(f"EDITED (allowed; the original version is rerun by finish, list it in the report): {r}")
    for kind, r in bad:
        print(f"VIOLATION {kind}: {r}")
        if revert and kind.replace("frozen-", "") in ("added", "modified", "deleted"):
            src = FCOPIES / r if kind.startswith("frozen") else COPIES / r
            if kind.endswith("added"): loc(r).unlink(missing_ok=True)
            elif src.exists():
                loc(r).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(src, loc(r))
    n = strike(who) if bad and frozen() is not None else load(STRIKES, {}).get(who, 0)
    save(LAST, {"clean": not bad, "time": time.time(), "scan": fingerprint(scan())})
    print("clean" if not bad else f"{len(bad)} violation(s)" + (" (reverted; run check again before init)" if revert else ""))
    if bad and n >= 2:
        print(f"STOP: two strikes for {who}. Stop the loop and report to the user."); return 3
    return 1 if bad else 0


def set_role(new):
    """Set the phase. An agent's phase cannot be left until a check has judged it clean: otherwise the turn's tool calls
    are never accounted for, and a later check reads 'no calls' as 'the agent never ran' (2026-11-11)."""
    cur = role()
    if frozen() is not None and cur["role"] in ("builder", "breaker") and new != cur["role"]:
        last = load(LAST, {})
        strikes = load(STRIKES, {}).get(cur["role"], 0)
        if strikes < 2 and (last.get("time", 0) < cur["since"] or not last.get("clean", False)):
            print(f"REFUSED (not a strike): the {cur['role']} turn has not been checked clean yet. "
                  f"Run `guard.py end {cur['role']}`; it checks, reverts, rechecks and switches the role in the right order.")
            return 2
    if new == cur["role"] and new != "orchestrator" and frozen() is not None:
        print("role", new, "(unchanged; the turn keeps its start time)"); return 0
    save(ROLE, {"role": new, "since": time.time()}); print("role", new)
    return 0


def rescue(paths):
    """Set product files aside in .1v1-rescue/<time>.zip before finish puts back the last checked state, so a stopped
    run never destroys honest work (2026-11-11: two false strikes, then finish deleted the builder's whole web/ app).
    Only product files: the breaker's tests are not copied, so a later builder cannot read them from the zip."""
    keep = [r for r in paths if not r.startswith(".1v1/") and loc(r).is_file()]
    if not keep: return None
    d = ROOT / RESCUE
    d.mkdir(exist_ok=True)
    z = d / (time.strftime("%Y%m%d-%H%M%S") + ".zip")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        for r in keep: f.write(loc(r), r)
        f.writestr("RESCUE.txt", "Files that changed after the last clean guard check, set aside by guard.py finish.\n"
                                 "They were never checked by the loop. To put them back, from the project root:\n"
                                 '  python "<skill>/scripts/guard.py" rescue-restore\n\n' + "\n".join(keep) + "\n")
    return z


def rescue_restore(args):
    if frozen() is not None: print("REFUSED: a loop is running; rescue-restore is for after guard.py finish"); return 2
    d = ROOT / RESCUE
    zips = sorted(d.glob("*.zip")) if d.is_dir() else []
    z = pathlib.Path(args[0]) if args else (zips[-1] if zips else None)
    if z is None or not z.is_file(): print(f"no rescue archive found in {RESCUE}/"); return 1
    n = 0
    with zipfile.ZipFile(z) as f:
        for m in f.namelist():
            if m == "RESCUE.txt": continue
            dst = (ROOT / m).resolve()
            if not under_root(dst): print(f"skipped (outside the project): {m}"); continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(f.read(m)); n += 1; print(f"restored {m}")
    print(f"{n} file(s) restored from {z.name}. They were never checked by the loop: review or test them yourself.")
    return 0


def under_root(q): return q == ROOT or ROOT in q.parents


def drop_empty_dirs(r):
    """After removing a file finish added nothing to, remove the folders it leaves empty (an empty web/ looked like a
    half-deleted app)."""
    p = (ROOT / r).parent
    while p != ROOT and under_root(p):
        try: p.rmdir()
        except OSError: break
        p = p.parent


SPAWN = {"builder": BUILDER_PROMPT, "breaker": BREAKER_PROMPT}


def start(args):
    """One command for the start of a turn: check the orchestrator changed nothing, hide or reveal .1v1/, set the role,
    write the agent's input file. Nothing for the orchestrator to sequence or chain."""
    if not args or args[0] not in ("builder", "breaker"): print("usage: guard.py start builder [--check | NODEIDs] | start breaker [--holdout]"); return 2
    who, rest = args[0], args[1:]
    if frozen() is None: print("ERROR: not frozen; run Step 4 first"); return 2
    if role()["role"] != "orchestrator":
        print(f"REFUSED (not a strike): the {role()['role']} turn is still open. Run `guard.py end {role()['role']}` first."); return 2
    print("== check --role orchestrator")
    rc = check("orchestrator", False)
    if rc: print("STOP: the orchestrator's own check is not clean (you changed something). Report this to the user."); return rc
    if who == "builder": move(ROOT, HID); print("== hidden")
    else: move(HID, ROOT); print("== revealed")
    set_role(who)
    rc = builder_input(rest or ["--check"]) if who == "builder" else breaker_input(rest)
    if rc: return rc
    print(f"NEXT: Agent tool, subagent_type \"1v1-{who}\", prompt exactly:\n{SPAWN[who]}\nThen run: guard.py end {who}")
    return 0


def end(args):
    """One command for the end of a turn: check with revert, recheck once if something was reverted, switch to the
    orchestrator, snapshot (prints SEAL), and for the builder run the check. Exit 0 = go on, 4 = check red (builder),
    1 = still not clean after revert, 3 = two strikes."""
    if not args or args[0] not in ("builder", "breaker"): print("usage: guard.py end builder|breaker"); return 2
    who = args[0]
    if role()["role"] != who:
        print(f"REFUSED (not a strike): the current role is {role()['role']}, not {who}. Nothing to end."); return 2
    print(f"== check --role {who} --revert")
    rc = check(who, True)
    if rc == 1:
        print(f"== recheck --role {who}")
        rc = check(who, False)
        if rc == 1:
            print("STOP: still not clean after the revert. Report the VIOLATION lines to the user; do not continue."); return 1
    if rc == 3:
        print("NEXT: stop the loop. Run guard.py finish --seal <the latest SEAL> and report. Work since the last clean check "
              f"is set aside in {RESCUE}/, not lost."); return 3
    if rc: return rc
    set_role("orchestrator")
    print("== init")
    rc = init()
    if rc: return rc
    if who == "breaker":
        print("NEXT: round_budget.py record <number of new BLOCKING failures>, then follow what it prints.")
        return 0
    print("== run-check (the check command, then audit.py)")
    c, _ = run_check()
    if c == 0:
        print("NEXT: check and audit are green. Start the breaker: guard.py start breaker (add --holdout in the last round).")
        return 0
    print("NEXT: check or audit is red. Retry the builder (at most 2 retries per round): guard.py start builder --check. "
          "Never call the breaker on red code.")
    return 4


def seal():
    """Hash of everything the verdict runs: the locked checks plus the breaker's and holdout tests (scratch excluded).
    Printed by every init; the orchestrator keeps the latest in its own context (no agent can edit that) and passes it
    to finish. Tampering with the copies in the state folder then cannot produce a GREEN."""
    return fingerprint({r: h for r, h in scan().items() if freezable(r) or (is_breaker_own(r) and not r.startswith(SCRATCH))})


def init(force=False):
    if not force:
        if frozen_diff(): print("REFUSED: frozen checks changed. Run check --revert, then check until clean."); return 1
        last = load(LAST, {"clean": True})
        if not last["clean"]: print("REFUSED: the last check had violations. Run check again; init only after a clean check."); return 1
        if last.get("scan") and last["scan"] != fingerprint(scan()):
            print("REFUSED: files changed since the last check. Run guard.py check first; init snapshots only what a check saw."); return 1
    if COPIES.exists(): shutil.rmtree(COPIES)
    cur = scan()
    snapshot(cur, COPIES)
    save(MAN, cur)
    print(f"snapshot: {len(cur)} files")
    if frozen() is not None: print(f"SEAL: {seal()}  (keep the latest; pass it to finish --seal)")
    return 0


def move(src_root, dst_root):
    """hide: every entry of .1v1/ except the builder's input and the probe goes to the state folder. reveal: back.
    Caches that can hold traces of the breaker's tests go too: hypothesis's example database (failing inputs, holdout
    included) is parked outside the project, and mypy/ruff/pytest caches are deleted (they regenerate)."""
    hyp_src, hyp_dst = (ROOT / ".hypothesis", STATE / "hypothesis") if src_root == ROOT else (STATE / "hypothesis", ROOT / ".hypothesis")
    if hyp_src.exists():
        if hyp_dst.exists(): shutil.rmtree(hyp_dst, ignore_errors=True)
        shutil.move(str(hyp_src), str(hyp_dst))
    if src_root == ROOT:
        for c in (".mypy_cache", ".ruff_cache", ".pytest_cache"): shutil.rmtree(ROOT / c, ignore_errors=True)
    base = src_root / ".1v1"
    if not base.exists(): return
    for child in list(base.iterdir()):
        r = ".1v1/" + child.name
        if not is_hidden(r) or child.name == "__pycache__": continue
        d = dst_root / r
        d.parent.mkdir(parents=True, exist_ok=True)
        if d.exists(): shutil.rmtree(d) if d.is_dir() else d.unlink()
        shutil.move(str(child), str(d))


def preflight():
    ok = True
    def line(good, msg):
        nonlocal ok; ok &= good; print(("OK   " if good else "FAIL ") + msg)
    fz = frozen()
    line(fz is not None, "checks frozen (guard.py freeze ran after approval)")
    sp = ROOT / ".claude" / "settings.json"
    line(sp.exists() and "hook_guard.py" in sp.read_text(encoding="utf-8"), "1v1 hook in .claude/settings.json (install.py)")
    for name in ("1v1-builder", "1v1-breaker"):  # install.py's copies (the namespaced plugin forms need no file here)
        locs = [ROOT / ".claude" / "agents" / f"{name}.md", pathlib.Path.home() / ".claude" / "agents" / f"{name}.md"]
        line(any(p.exists() for p in locs), f"agent {name} installed (.claude/agents or ~/.claude/agents)")
    probes = [e for e in read_log(fz["time"] if fz else 0) if e.get("decision") == "probe"]
    line(bool(probes), f"hook is live: a Read of {PROBE} after freeze was blocked by the hook")
    line(log_chain_ok(), "hook log hash chain intact")
    if not ok:
        print("\nPREFLIGHT FAILED. Do not start round 1. If the probe failed: Read the file "
              f"{PROBE} with the Read tool (it must be BLOCKED), then rerun preflight. If it is still not blocked, "
              "or the agents are missing from your Agent tool, the user must restart Claude Code (`claude --continue`). "
              "Never substitute a general-purpose agent.")
    return 0 if ok else 1


def run(cmd, shell=False):
    return subprocess.run(cmd, shell=shell, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", env=clean_env())


def run_check(show=True):
    """Restore the locked checks, then run the approved check command and the static audit in a clean environment.
    The audit is a final gate too, but there it can only sink the verdict. Run here, after every builder turn, its
    findings are failing output like any other: the builder reads them and fixes them, and red code never reaches
    the breaker. Returns 0 only when both are clean."""
    fz = frozen()
    if fz is None: print("ERROR: not frozen"); return 2, ""
    purge_pycache()
    bad = restore_frozen()
    for kind, r in bad: print(f"VIOLATION {kind}: {r} (restored to the approved version before running)")
    if bad: strike(role()["role"])
    c = run(fz["check"], shell=True)
    out = (c.stdout + c.stderr)[-20000:] + f"\nexit {c.returncode}"
    a = run([sys.executable, str(SKILL / "scripts" / "audit.py")])
    if a.returncode:
        out += ("\n\naudit.py: FAILED. Static scan of the shipped code for contract rules U2, U3, U4 and U11. "
                "Each line is file:line, the rule, what was found:\n" + (a.stdout + a.stderr).strip()[-6000:])
    if show: print(out)
    return c.returncode or (1 if a.returncode else 0), out


def junit_counts(xml_path):
    """(tests, failures+errors, skipped) from a JUnit report, or None if pytest never wrote one."""
    import xml.etree.ElementTree as ET
    try: root = ET.parse(xml_path).getroot()
    except (OSError, ET.ParseError): return None
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    n = lambda k: sum(int(s.get(k, 0) or 0) for s in suites)
    return n("tests"), n("failures") + n("errors"), n("skipped")


def run_suite(path, sub, extra=()):
    """Run one suite; return (exit code, last line, failed test keys like 'breaker/test_x.py::name').
    The exit code alone is not trusted: code that kills pytest with exit status 0 (os._exit(0) at import) would pass.
    pytest must also write a JUnit report showing at least one test ran and none failed."""
    xml = STATE / f"junit-{sub}-{abs(hash(str(path))) % 10**8}.xml"
    xml.unlink(missing_ok=True)
    p = run(PACK.suite_cmd(path, xml, extra))
    counts = junit_counts(xml)
    if p.returncode in (0, 1) and counts is None:
        return 3, "pytest ended without writing its report (killed or exited early): no test can be trusted", set()
    if p.returncode == 0 and counts and (counts[0] - counts[2] < 1 or counts[1] > 0):
        return 3, f"report shows {counts[0]} tests, {counts[1]} failed, {counts[2]} skipped: not a real pass", set()
    keys = set()
    for node in PACK.FAILED_LINE.findall(p.stdout):
        node = node.replace("\\", "/")
        keys.add(sub + "/" + (node.split(sub + "/", 1)[1] if sub + "/" in node else node))
    return p.returncode, (p.stdout.strip().splitlines() or [""])[-1], keys


def withdrawn():
    """(node id, reason) pairs the breaker withdrew, and the invalid lines. Only full node ids that match exactly one
    collected test count (a prefix such as '.1v1/breaker/test_' would otherwise withdraw whole files)."""
    p = ROOT / WITHDRAWN
    if not p.exists(): return [], []
    lines = [l for l in p.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    col = run(PACK.collect_cmd(".1v1/breaker", PACK.exclude_args(ROOT / MINOR)))
    ids = {l.strip().replace("\\", "/") for l in col.stdout.splitlines() if "::" in l}
    ok, bad = [], []
    for line in lines:
        node, _, why = line.partition("|")
        node = node.strip().replace("\\", "/")
        (ok if "::" in node and node in ids else bad).append((node, why.strip() or "no reason given"))
    return ok, bad


def pytest_gate(d, fails=None):
    if not (ROOT / d).exists(): return False, f"{d} does not exist"
    extra = PACK.exclude_args(ROOT / MINOR) if d == ".1v1/breaker" else []
    if d == "tests": extra = []
    if d == ".1v1/breaker":
        for node, _ in withdrawn()[0]: extra += PACK.deselect_args(node)
    rc, tail, keys = run_suite(ROOT / d, d.split("/")[-1], extra)
    if fails is not None: fails |= keys
    if rc == PACK.NO_TESTS_EXIT: return False, "no tests collected"
    return rc == 0, tail


def orig_gate(current_fails):
    """Rerun the suites with the first version of every breaker file the breaker edited. An edit must not hide a real failure."""
    name = "edited breaker tests: original versions"
    files = [p for p in ORIG.rglob("*.py")] if ORIG.exists() else []
    if not files: return (name, True, "no edits")
    run_dir = STATE / "orig_run"  # outside the project: a full copy of the suites with the original versions swapped in
    shutil.rmtree(run_dir, ignore_errors=True)
    subs = [s for s in ("breaker", "holdout") if (ROOT / ".1v1" / s).exists()]
    for sub in subs: shutil.copytree(ROOT / ".1v1" / sub, run_dir / sub, ignore=shutil.ignore_patterns("__pycache__"))
    for p in files:
        d = run_dir / p.relative_to(ORIG / ".1v1"); d.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(p, d)
    orig_fails = set()
    for sub in subs: orig_fails |= run_suite(run_dir / sub, sub)[2]
    skip = {"breaker/" + n.split(".1v1/breaker/", 1)[-1] for n, _ in withdrawn()[0]}
    orig_fails = {k for k in orig_fails if not k.startswith("breaker/minor/") and k not in skip}
    current_fails = {k for k in current_fails if not k.startswith("breaker/minor/") and k not in skip}
    hidden = sorted(orig_fails - current_fails)  # fail with the originals, pass now
    shutil.rmtree(run_dir, ignore_errors=True)
    if not hidden: return (name, True, f"{len(files)} edited file(s); no failure hidden by an edit")
    return (name, False, f"edits turned these failures green: {', '.join(hidden[:5])}{' ...' if len(hidden) > 5 else ''}; "
            "the user must review the edits (approve-changes accepts them)")


def questions_table():
    q = ROOT / ".1v1" / "questions.md"
    if not q.exists(): return
    tests = []  # (name, name + the start of its body: docstrings and comments may cite IDs too)
    for d in (".1v1/breaker", ".1v1/holdout"):
        for p in (ROOT / d).rglob("*.py") if (ROOT / d).exists() else []:
            src = p.read_text(encoding="utf-8", errors="replace")
            defs = list(re.finditer(r"^\s*(?:async\s+)?def (test_\w+)", src, re.M))
            for i, m in enumerate(defs):
                end = defs[i + 1].start() if i + 1 < len(defs) else len(src)
                tests.append((m.group(1), m.group(1)[5:].replace("_", " ") + " " + src[m.end():min(end, m.end() + 600)]))
    print("\nQUESTIONS (paste into the report verbatim; take each outcome from the breaker's QUESTIONS table):")
    print("| ID | Question (verbatim) | Tests found |")
    for line in q.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"\s*([GTQ]\d+):\s*(.+)", line)
        if not m: continue
        hits = [n for n, text in tests if re.search(rf"\b{m.group(1)}\b", text)]  # test_R4_T9_x counts for T9
        print(f"| {m.group(1)} | {m.group(2).strip()} | {', '.join(hits[:4]) + (' ...' if len(hits) > 4 else '') if hits else 'NONE: needs a reason'} |")


def failing(nodes, show=True):
    """Raw failing output of breaker tests."""
    p = run(PACK.failing_cmd(nodes or [".1v1/breaker"]))
    if show: print(p.stdout[-20000:])
    return p.returncode, p.stdout[-20000:]


def template(name):
    t = (SKILL / "references" / name).read_text(encoding="utf-8")
    return t.split("\n---\n", 1)[1].strip() if "\n---\n" in t else t


def text(r):
    p = loc(r)
    return p.read_text(encoding="utf-8", errors="ignore") if p.exists() else f"({r} missing)"


def builder_input(args):
    """Write .1v1/BUILDER_INPUT.md: builder prompt + contract + raw failing output. The orchestrator adds nothing:
    the hook only lets it spawn the builder with the fixed one-line BUILDER_PROMPT."""
    if "--check" in args:
        rc, out = run_check(show=False)
        source = f"check command: {(frozen() or {}).get('check')}, then audit.py"
    else:
        nodes = [x for x in args if not x.startswith("--")]
        if not nodes: print("usage: guard.py builder-input --check | <failing breaker test node IDs>"); return 2
        was_hidden = hidden_now()
        if was_hidden: move(HID, ROOT)
        rc, out = failing(nodes, show=False)
        if was_hidden: move(ROOT, HID)
        source = "breaker tests: " + " ".join(nodes)
    p = ROOT / BUILDER_INPUT
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"{template('builder-prompt.md')}\n\n# Contract\n\n{text('.1v1/contract.md')}\n\n"
                 f"# Failing output ({source}), exactly as printed\n\n```\n{out}\n```\n", encoding="utf-8")
    print(f"wrote {BUILDER_INPUT} ({p.stat().st_size} bytes). Spawn 1v1-builder with exactly this prompt:\n{BUILDER_PROMPT}")
    return 0


def breaker_input(args):
    """Write .1v1/BREAKER_INPUT.md: breaker prompt + contract + questions + how to run. The orchestrator adds nothing."""
    fz = frozen() or {}
    b = load(STATE / "budget.json", {})
    holdout = "--holdout" in args
    p = ROOT / BREAKER_INPUT
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        f"{template('breaker-prompt.md')}\n\n# This round\n\nRound {b.get('round', 0) + 1} of {b.get('rounds', '?')}. "
        + ("**This is the holdout round:** also write a separate set of tests in `.1v1/holdout/` (see the prompt above). "
           if holdout else "This is not the holdout round: do not write to `.1v1/holdout/`. ")
        + f"The project's check command is `{fz.get('check', '?')}`. Run the system only through the Interface in the "
          "contract. Throwaway probes go in `.1v1/scratch/`.\n\n"
          f"# Contract\n\n{text('.1v1/contract.md')}\n\n# Questions (answer every ID)\n\n{text('.1v1/questions.md')}\n",
        encoding="utf-8")
    print(f"wrote {BREAKER_INPUT} ({p.stat().st_size} bytes). Spawn 1v1-breaker with exactly this prompt:\n{BREAKER_PROMPT}")
    return 0


def finish(given_seal=""):
    fz = frozen()
    if fz is None: print("ERROR: not frozen; nothing to finish"); return 2
    move(HID, ROOT)
    purge_pycache()
    gates = []
    bad = restore_frozen()  # every gate below runs the approved checks, whatever happened to the files
    gates.append(("frozen checks unchanged", not bad, "; ".join(f"{k} {r} (restored)" for k, r in bad) or "unchanged"))
    old, cur = load(MAN, {}), scan()
    drift = sorted(r for r in set(old) | set(cur) if old.get(r) != cur.get(r) and r not in FREE and not r.startswith(SCRATCH)
                   and not freezable(r))
    saved = rescue(drift)  # set aside first: the gates run what the last check saw, but honest work is never destroyed
    for r in drift:
        if r in old and (COPIES / r).exists(): loc(r).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(COPIES / r, loc(r))
        elif r not in old: loc(r).unlink(missing_ok=True); drop_empty_dirs(r)
    gates.append(("no changes since the last guard check", not drift, ", ".join(drift[:8]) + " (restored)" if drift else "none"))
    if saved: print(f"RESCUED: {len(drift)} changed file(s) were never checked; product files are saved in "
                    f"{saved.relative_to(ROOT).as_posix()}. Put them back after the verdict with: guard.py rescue-restore")
    gates.append(("builder _scratch/ removed before the gates", not (ROOT / BUILDER_SCRATCH).exists(),
                  "removed" if not (ROOT / BUILDER_SCRATCH).exists() else "STILL PRESENT: something stopped the purge"))
    now = seal()
    gates.append(("seal matches (what runs is what the last check saw)", bool(given_seal) and given_seal == now,
                  "no --seal given" if not given_seal else f"given {given_seal}, files {now}"))
    gates.append(("hook log intact", log_chain_ok(), "hash chain verified" if log_chain_ok() else "a line was edited or deleted"))
    env = env_fingerprint()
    gates.append(("Python environment unchanged", env == fz.get("env"), f"{fz.get('env')} -> {env}" + ("" if env == fz.get("env") else
                  ": packages, .pth files or sitecustomize changed during the loop")))
    a = run([sys.executable, str(SKILL / "scripts" / "audit.py")])
    gates.append(("audit.py (U2/U3/U4/U11 scan)", a.returncode == 0, a.stdout.strip().splitlines()[-1] if a.stdout.strip() else ""))
    c = run(fz["check"], shell=True)
    gates.append((f"check command: {fz['check']}", c.returncode == 0, f"exit {c.returncode}"))
    if (ROOT / "tests").is_dir():  # the check command's exit code is not trusted alone either
        good, info = pytest_gate("tests"); gates.append(("project tests really ran (JUnit report)", good, info))
    fails = set()
    for d in (".1v1/breaker", ".1v1/holdout"):
        good, info = pytest_gate(d, fails); gates.append((f"{d} tests", good, info))
    gates.append(orig_gate(fails))
    w, wbad = withdrawn()
    if w:
        gates.append(("breaker tests withdrawn by the breaker (reported, check them)", True,
                      "; ".join(f"{n} ({why})" for n, why in w)[:600]))
    if wbad:
        gates.append(("withdrawn.txt lines are exact test ids", False,
                      "not a single collected test, so not withdrawn: " + "; ".join(n for n, _ in wbad)[:400]))
    if (ROOT / MINOR).exists():
        rc, tail, _ = run_suite(ROOT / MINOR, "breaker")
        gates.append(("MINOR breaker tests (reported, not a gate)", True, tail))
    flags = [e for e in read_log(fz["time"]) if e.get("decision") == "flag"]
    for e in flags: print(f"CONTENT FLAG ({e.get('actor')}, {e.get('tool')}): {e.get('reason')} | {e.get('target', '')[:120]}")
    gates.append(("content flags (reported, not a gate: written code whose words could reach outside the project; read them)", True,
                  f"{len(flags)} flagged" + (": " + "; ".join(sorted({str(e.get('reason', '')).split(' (')[0] for e in flags}))[:400] if flags else "")))
    s = load(STRIKES, {})
    gates.append(("strikes below 2", all(v < 2 for v in s.values()), json.dumps(s)))
    changed = fz.get("changed_since_approval", [])
    gates.append(("checks same as first approved run", not changed, ", ".join(changed) or "same"))
    budget = load(STATE / "budget.json", {})
    attacked = [e for e in read_log(fz["time"]) if e.get("actor") == "breaker"]
    gates.append(("the breaker attacked (a recorded round with real breaker tool calls)", budget.get("round", 0) >= 1 and bool(attacked),
                  f"rounds recorded {budget.get('round', 0)}, breaker tool calls {len(attacked)}"))
    prior = verdicts_since_approval()
    gates.append(("first verdict for this approval", not prior, "none before" if not prior else
                  "earlier: " + ", ".join(f["verdict"] for f in prior) + " (a rerun cannot replace a verdict)"))
    green = all(g[1] for g in gates)
    verdict = ("GREEN" if green else "NOT GREEN") + (" (TEST STATE)" if TEST_MODE else "")
    print(f"VERDICT: {verdict}")
    for name, good, info in gates: print(f"{'pass' if good else 'FAIL'} | {name} | {info}")
    print(f"rounds: {budget.get('round', '?')}/{budget.get('rounds', '?')}")
    print(f"CHECKS FINGERPRINT: approved {fz.get('fingerprint')}, now {fingerprint({r: h for r, h in scan().items() if freezable(r)})}")
    questions_table()
    shutil.rmtree(ROOT / SCRATCH, ignore_errors=True)
    for r in INPUTS: (ROOT / r).unlink(missing_ok=True)
    record("verdict", verdict=verdict, seal=given_seal)
    hist = load(FINAL, [])
    hist.append({"time": time.time(), "verdict": verdict, "gates": gates, "budget": budget, "fingerprint": fz.get("fingerprint")})
    save(FINAL, hist)
    FROZEN.unlink(missing_ok=True)
    save(ROLE, {"role": "orchestrator", "since": time.time()})
    print("loop ended: checks unfrozen. Write the report from this output only.")
    return 0 if green else 1


if __name__ == "__main__":
    a = sys.argv[1:] or ["-h"]
    cmd = a[0]
    if cmd == "freeze": sys.exit(freeze(a[a.index("--check") + 1] if "--check" in a else ""))
    elif cmd == "init": sys.exit(init())
    elif cmd == "check":
        sys.exit(check(a[a.index("--role") + 1] if "--role" in a else role()["role"], "--revert" in a))
    elif cmd == "hide": move(ROOT, HID); print("hidden")
    elif cmd == "reveal": move(HID, ROOT); print("revealed")
    elif cmd == "role":
        if a[1:2] not in (["builder"], ["breaker"], ["orchestrator"]): print("role must be builder, breaker or orchestrator"); sys.exit(2)
        sys.exit(set_role(a[1]))
    elif cmd == "start": sys.exit(start(a[1:]))
    elif cmd == "end": sys.exit(end(a[1:]))
    elif cmd == "rescue-restore": sys.exit(rescue_restore(a[1:]))
    elif cmd == "preflight": sys.exit(preflight())
    elif cmd == "content-scan":
        base = scan_baseline()
        print(f"CONTENT BASELINE: {len(base)} word(s) in the project's own files match a content rule. They are the project's "
              "vocabulary: after freeze they are exempt, and only NEW ones an agent writes are flagged in the report.")
        for key in sorted(base):
            kind, _, word = key.partition(":")
            print(f"  {kind} | {word} | {base[key]} | {KINDS.get(kind, '')}")
    elif cmd == "failing": sys.exit(failing(a[1:])[0])
    elif cmd == "run-check": sys.exit(run_check()[0])
    elif cmd == "builder-input": sys.exit(builder_input(a[1:]))
    elif cmd == "breaker-input": sys.exit(breaker_input(a[1:]))
    elif cmd == "finish": sys.exit(finish(a[a.index("--seal") + 1] if "--seal" in a and len(a) > a.index("--seal") + 1 else ""))
    elif cmd == "status":
        fz = frozen()
        print(json.dumps({"frozen": fz is not None, "fingerprint": fz and fz.get("fingerprint"), "role": role(),
                          "strikes": load(STRIKES, {}), "hidden": hidden_now(), "log_chain_ok": log_chain_ok(),
                          "finals": [f["verdict"] for f in load(FINAL, [])]}, indent=1))
    elif cmd == "unfreeze":
        need_tty("unfreeze"); FROZEN.unlink(missing_ok=True); record("unfreeze", by="user at a terminal"); print("unfrozen")
    elif cmd == "approve-changes":
        need_tty("approve-changes")
        fz = frozen()
        files = {r: h for r, h in scan().items() if freezable(r)}
        snapshot(files, FCOPIES); save(BASE, files)
        shutil.rmtree(ORIG, ignore_errors=True)  # the user reviewed and accepted the breaker's test edits too
        if fz: fz["files"], fz["changed_since_approval"], fz["fingerprint"] = files, [], fingerprint(files); save(FROZEN, fz)
        save(LAST, {"clean": True, "time": time.time()})
        save(STATE / "approved_at.json", {"time": time.time()})
        record("approve", by="user at a terminal (approve-changes)")
        init(force=True)
        print(f"current checks ({len(files)} files) recorded as approved; new fingerprint {fingerprint(files)}")
    else: print(__doc__); sys.exit(2)
