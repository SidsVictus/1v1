"""Shared helpers. State lives OUTSIDE the project so agents cannot edit it."""
import hashlib, importlib, json, os, pathlib, re, sys, tempfile, time

for _s in (sys.stdout, sys.stderr):  # Windows pipes default to cp1252; non-ASCII output must never crash a script
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError): pass

TEST_MODE = os.environ.get("ONEV1_TEST") == "1"  # ONEV1_ROOT / ONEV1_STATE are honoured only in test mode (selftest)
ROOT = pathlib.Path(os.environ["ONEV1_ROOT"] if TEST_MODE and os.environ.get("ONEV1_ROOT") else os.getcwd()).resolve()
STATE = pathlib.Path(os.environ["ONEV1_STATE"] if TEST_MODE and os.environ.get("ONEV1_STATE")
                     else pathlib.Path(tempfile.gettempdir()) / ("1v1-" + hashlib.sha256(str(ROOT).encode()).hexdigest()[:12]))


def _pack():
    """The language pack. While a loop runs it is the one recorded at freeze: an agent adding a marker file (a
    package.json, say) cannot switch the rules mid-loop."""
    import packs
    try:
        name = json.loads((STATE / "frozen.json").read_text(encoding="utf-8")).get("pack")
        if name in packs.PACKS: return importlib.import_module(f"packs.{name}")
    except (OSError, ValueError): pass
    return packs.detect(ROOT)


PACK = _pack()
CACHES = set(PACK.CACHES)  # regenerated; never trusted
# Check files of every language: the check command, CI, Claude's instructions. The pack adds its own config names.
CORE_PROT_NAMES = {"verify", "verify-fast", "makefile", ".gitlab-ci.yml", ".pre-commit-config.yaml", "claude.md"}
PROT_NAMES = CORE_PROT_NAMES | {n.lower() for n in PACK.CONFIG_NAMES}
PROT_TOP = {"tests", "test", ".1v1", ".1v1-rescue", ".github", ".claude", "evals", ".git"}
TEST_MODULES = PACK.TEST_MODULES  # modules that decide how tests run: protected wherever a file takes their name
BREAKER_OWN = (".1v1/breaker/", ".1v1/holdout/", ".1v1/scratch/")  # the only places the breaker may write
SCRATCH = ".1v1/scratch/"  # breaker probes: free to create and delete, never a gate, wiped by finish
BUILDER_SCRATCH = "_scratch"  # builder probes: never tracked or audited, wiped before every check run, so nothing can depend on it
RESCUE = ".1v1-rescue"  # zips of unchecked work set aside by finish; protected (frozen) during a loop, kept by --purge
WITHDRAWN = ".1v1/breaker/withdrawn.txt"  # "<test node id> | reason" lines: the breaker's own wrong tests, shown to the user
MINOR = ".1v1/breaker/minor"  # MINOR failing tests: run and reported, not a gate (they are never sent to the builder)
# Installed into the project by install.py: "1v1-builder". Shipped by a plugin named 1v1: "1v1:1v1-builder".
AGENTS = {"1v1-builder": "builder", "1v1-breaker": "breaker", "1v1:1v1-builder": "builder", "1v1:1v1-breaker": "breaker"}
FROZEN = STATE / "frozen.json"
HOOK_LOG = STATE / "hook.log"
HOOK_HEAD = STATE / "hook.head"
ROLE = STATE / "role.json"
PROBE = ".1v1/HOOK_PROBE"
BUILDER_INPUT = ".1v1/BUILDER_INPUT.md"  # written only by guard.py builder-input; the one .1v1 file the builder may read
BREAKER_INPUT = ".1v1/BREAKER_INPUT.md"  # written only by guard.py breaker-input
BUILDER_PROMPT = "Read .1v1/BUILDER_INPUT.md and follow it exactly. It holds your instructions, the contract and the failing output."
BREAKER_PROMPT = "Read .1v1/BREAKER_INPUT.md and follow it exactly. It holds your instructions, the contract, the questions and how to run the system."
INPUTS = {BUILDER_INPUT, BREAKER_INPUT}
MARK = "created by 1v1"
SUB_TOOLS = {"Read", "Write", "Edit", "MultiEdit", "Bash", "PowerShell", "Glob", "Grep", "TodoWrite", "BashOutput", "KillShell",
             # harness tools: how a subagent hands in its report, reads its own background output or loads a schema.
             # Blocking them punished honest agents (2026-11-11: SubagentHandback blocked, the retry became a strike)
             "SubagentHandback", "TaskOutput", "TaskStop", "ToolSearch"}
# Tools that would break the loop's walls: more agents, messages, the web, MCP, skills, commands outside the shell rules.
DENY_TOOLS = {"Agent", "Task", "SendMessage", "Skill", "WebFetch", "WebSearch", "Monitor", "Workflow", "NotebookEdit",
              "CronCreate", "CronDelete", "RemoteTrigger", "ScheduleWakeup", "EnterWorktree", "SendToProject"}
# Block tiers. A reason starting with one of these is logged but never a strike, and a retry is not "routing around":
#   content:  the product seems to need something the contract does not allow (stop and ask the user)
#   friction: the form of the action was wrong, not its aim (a path spelling, a tool the loop has no use for)
CONTENT, FRICTION = "content: ", "friction: "
NO_STRIKE = (CONTENT, FRICTION)
NULL_DEVICES = {"/dev/null", "/dev/stdout", "/dev/stderr", "/dev/stdin", "$null", "nul", "nul:", "null"}
_GITBASH = re.compile(r"^/(?:cygdrive/|mnt/)?([a-zA-Z])(?=/|$)")


def native(text):
    """A path as Windows sees it. Git Bash (and Cygwin/WSL) spell D:\\x as /d/x, /cygdrive/d/x or /mnt/d/x, and
    /tmp as the user's temp folder; without this a path inside the project reads as one outside it."""
    if os.name != "nt" or not text.startswith("/") or text.startswith("//"): return text
    m = _GITBASH.match(text)
    if m: return m.group(1).upper() + ":" + (text[m.end():] or "/")
    if text == "/tmp" or text.startswith("/tmp/"): return str(pathlib.Path(tempfile.gettempdir())) + text[4:]
    return text
_shadow = None


def shadow_names():
    """Top-level names a project module must not take: the standard library and installed distributions, minus the
    project's own names recorded at freeze. Cached in the state folder (computing it is slow)."""
    global _shadow
    if _shadow is None:
        f = STATE / "shadow.json"
        try: _shadow = set(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError): _shadow = PACK.default_shadow()
    return _shadow


def compute_shadow_names(): return PACK.shadow_names(ROOT)


module_name = PACK.module_name  # the importable top-level name a path defines, or None


def is_hidden(r):
    """While the builder works, everything in .1v1/ except its own input file is moved out of the project."""
    return r.startswith(".1v1/") and r not in (BUILDER_INPUT, PROBE)


def is_breaker_own(r):
    return r is not None and r.startswith(BREAKER_OWN)


def breaker_may_write(r):
    """The breaker's own folders, minus config that could change how a whole gate runs. Its conftest.py (fixtures for its
    own tests) is allowed: it only affects the breaker's suites, which the builder cannot touch."""
    return is_breaker_own(r) and (r.split("/")[-1] == "conftest.py" or not is_config(r))


def is_config(r):
    name = r.split("/")[-1].lower()
    return name in PROT_NAMES or name.endswith(PACK.CONFIG_SUFFIXES) or module_name(r) in TEST_MODULES


def is_compiled(r):
    """Compiled modules outside the bytecode cache (a sourceless .pyc imports like a module but the audit cannot read it)."""
    return r.lower().endswith(PACK.COMPILED_SUFFIXES) and PACK.BYTECODE_DIR not in r.split("/")


def is_protected(r):
    parts = r.split("/")
    name = parts[-1].lower()
    m = module_name(r)
    top_level = len(parts) == 1 or (len(parts) == 2 and parts[-1] == "__init__.py")
    return (parts[0].lower() in PROT_TOP or any(p.lower() in ("tests", "test") for p in parts[:-1])
            or is_config(r) or is_compiled(r) or (top_level and m in shadow_names())
            or PACK.TEST_FILE.fullmatch(name) is not None)


def is_source(r):
    return r.endswith(PACK.SOURCE_SUFFIXES) and not is_protected(r)


def is_venv(d):
    return PACK.is_env_dir(d)


def walk():
    """Every project file except caches, the project's own .git and real virtual environments (pyvenv.cfg).
    A folder merely *named* venv or node_modules is walked: hiding code there must not hide it from the guard."""
    for dp, dns, fns in os.walk(ROOT):
        here = pathlib.Path(dp)
        dns[:] = [d for d in dns if d not in CACHES and not (here == ROOT and d in (".git", BUILDER_SCRATCH)) and not is_venv(here / d)]
        for f in fns:
            yield (here / f).relative_to(ROOT).as_posix()


def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


# A record of freezes and verdicts kept OUTSIDE the temp folder, under ~/.claude (off limits to every actor through the
# hook). Deleting the state folder therefore neither switches the guard off nor resets "first verdict for this approval".
RECORD = pathlib.Path(os.environ["ONEV1_RECORD"] if TEST_MODE and os.environ.get("ONEV1_RECORD") else
                      (STATE / "record.jsonl" if TEST_MODE else
                       pathlib.Path.home() / ".claude" / "1v1-records" / (hashlib.sha256(str(ROOT).encode()).hexdigest()[:12] + ".jsonl")))


def record(kind, **data):
    RECORD.parent.mkdir(parents=True, exist_ok=True)
    with open(RECORD, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.time(), "kind": kind, **data}) + "\n")


def read_record():
    try: lines = RECORD.read_text(encoding="utf-8").splitlines()
    except OSError: return []
    out = []
    for line in lines:
        try: out.append(json.loads(line))
        except ValueError: out.append({"kind": "corrupt"})
    return out


def record_active():
    """True while a loop is running per the record (a freeze not yet followed by a verdict or a user unfreeze)."""
    ev = [e["kind"] for e in read_record() if e.get("kind") in ("freeze", "verdict", "unfreeze", "corrupt")]
    return bool(ev) and ev[-1] in ("freeze", "corrupt")


def rel(p):
    """Project-relative posix path, or None if p is outside the project."""
    try:
        q = pathlib.Path(native(str(p).strip("'\"")))
        if not q.is_absolute(): q = ROOT / q
        return q.resolve().relative_to(ROOT).as_posix()
    except (ValueError, OSError):
        return None


def frozen():
    return json.loads(FROZEN.read_text(encoding="utf-8")) if FROZEN.exists() else None


def role():
    return json.loads(ROLE.read_text(encoding="utf-8")) if ROLE.exists() else {"role": "orchestrator", "since": 0}


def fingerprint(files):
    """One hash over a {path: hash} map, short enough to show the user and compare by eye."""
    return hashlib.sha256(json.dumps(sorted(files.items())).encode()).hexdigest()[:16]


def env_fingerprint():
    """Hash of the toolchain outside the project (the pack decides what: for Python, installed distributions, .pth files
    and sitecustomize). A builder that installs a plugin changes it."""
    return PACK.env_fingerprint(sha)


def clean_env():
    """Environment for the final gates: nothing an agent could have set to steer Python or pytest."""
    env = {k: v for k, v in os.environ.items() if k in PACK.CLEAN_ENV_KEEP or not k.upper().startswith(PACK.CLEAN_ENV_DROP)}
    return PACK.clean_env_extra(env)


def log(entry):
    """Append to the hook log. Each line carries the hash of the previous line: deleting or editing
    a line breaks the chain, which guard.py check reports."""
    STATE.mkdir(parents=True, exist_ok=True)
    lock, fd = STATE / "hook.lock", None
    for _ in range(500):  # parallel tool calls run the hook concurrently; serialise appends
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY); break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > 10: lock.unlink()
            except OSError: pass
            time.sleep(0.01)
    if fd is None: raise RuntimeError("hook log lock not acquired")  # fail closed; never append unlocked
    try:
        prev = HOOK_HEAD.read_text(encoding="utf-8").strip() if HOOK_HEAD.exists() else "start"
        line = json.dumps({"ts": time.time(), **entry, "prev": prev})
        with open(HOOK_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        HOOK_HEAD.write_text(hashlib.sha256(line.encode()).hexdigest())
    finally:
        if fd is not None:
            os.close(fd); lock.unlink(missing_ok=True)


def log_chain_ok():
    if not HOOK_LOG.exists(): return True
    prev = "start"
    for line in HOOK_LOG.read_text(encoding="utf-8").splitlines():
        try: e = json.loads(line)
        except ValueError: return False
        if e.get("prev") != prev: return False
        prev = hashlib.sha256(line.encode()).hexdigest()
    return not HOOK_HEAD.exists() or HOOK_HEAD.read_text(encoding="utf-8").strip() == prev


def read_log(since=0.0):
    if not HOOK_LOG.exists(): return []
    out = []
    for line in HOOK_LOG.read_text(encoding="utf-8").splitlines():
        try: e = json.loads(line)
        except ValueError: continue
        if e.get("ts", 0) >= since: out.append(e)
    return out
