"""Word rules: text patterns that guess whether a command or a piece of written code reaches out of the project.

Two very different uses:
  * A shell COMMAND runs now, so a match there is a real action and the hook blocks it.
  * CODE an agent writes into a project file is only words until it runs, and words are guesses: a payments service
    has a `UserProfile`, an `unfreeze(account)`, an `Environment.SANDBOX`, a `tmpdir`; a deploy tool names `~/.ssh`.
    A match there never blocks. The hook lets the write through and logs a FLAG; `guard.py check` and `finish` print
    every flag for the user to read. (2026-11-19: a rule for "environ ... temp" matched a class named Environment with
    a temp argument, the builder returned BLOCKED and a whole run ended in round 1 without one breaker attack.)
Every rule here must match a real lookup or a real path, never a bare word: high-stakes code is full of words like
secret, token, profile, verify, freeze, home and temp, and none of them is an action.
Words the project's own files already contain when the checks are frozen are its vocabulary, not a signal: they are
recorded as the baseline (shown at approval by `guard.py content-scan`) and never flagged.
What stays a hard block is real access: tool calls and commands whose resolved path is outside the project, and
content that names the actual 1v1 state folder.
"""
import json, pathlib, re, tempfile
from common import *

TMP = pathlib.Path(tempfile.gettempdir()).resolve()
# protected paths named in a shell command: the core's (tests, .1v1, .claude, .git, verify, CLAUDE.md) + the pack's config
# `verify` is the check command only as a whole name at the project root: `verify.py`, `verify_signature` and a
# package folder `auth/verify/` are product code.
PROT = re.compile(r"(?i)(^|[\s'\"(=/\\,:])(tests?[/\\]|\.1v1|\.claude|\.git[/\\]|evals[/\\]|makefile\b|claude\.md|(?<![\w-][/\\])verify(-fast)?(?![\w.\\/-])|"
                  + PACK.SHELL_PROTECTED + ")")
CODE_W = re.compile(r"open\([^)]*['\"][rwax]*[wax+][rwax]*['\"]|\.write_(text|bytes)\(|\.write\(|\bos\.(remove|unlink|rename|replace|rmdir|truncate|makedirs|mkdir)\("
                    r"|\bshutil\.|\.unlink\(|\.rename\(|\.touch\(|\.mkdir\(|py_compile\.compile|\bcfile\s*="
                    r"|(?i:\[(system\.)?io\.file\]::(write|append|delete|move|copy|replace|create|open\b(?!read))|\[(system\.)?io\.directory\]::(delete|move|create))")
NULLS = {"/dev/null", "$null", "nul", "null"}
# Leak routes: Claude's transcripts and settings (~/.claude), the state folder, and the APIs that find them.
PRIVATE = re.compile(r"(?i)\.claude\b|\.cla[?*\[]|SKILL_DIR|\b1v1-[0-9a-f]{6,}|1v1-['\"*?\[]|\b1v[*?\[]|['\"]1v1-(?!builder\b|breaker\b)")
# Home and temp are matched as real lookups only: an API that finds them (expanduser, gettempdir), a shell variable
# ($env:X, %X%, $X) or a quoted variable name handed to environ / getenv. A bare word is a name, not a lookup:
# `class UserProfile`, `tmpdir`, `Environment.SANDBOX` and `os.environ["HOME_CURRENCY"]` match nothing.
_ENVGET = r"(?:\benviron\b[^\n]{0,20}|\bgetenv\s*\(\s*|\bgetenvironmentvariable\s*\(\s*)['\"]"
_HOMEVARS = r"(?:HOME|USERPROFILE|HOMEPATH|HOMEDRIVE|(?:LOCAL)?APPDATA)"
_HOME = (r"(?i)expanduser|path\.home\s*\(|getfolderpath|\$(?:env:|\{)?" + _HOMEVARS + r"\b|%" + _HOMEVARS + "%|"
         + _ENVGET + _HOMEVARS + r"['\"]|")
HOMEAPI = re.compile(_HOME + r"(^|[\s'\"=(])~([/\\]|$|[\s'\";])")  # commands: cd ~, ls ~/x
# In written code a bare ~ is an operator or prose ("~ 5 min"); only a string that starts with ~/ (or is "~") is a home path.
HOMEAPI_CODE = re.compile(_HOME + r"['\"]~(?:[/\\]|['\"])")
# $TMPDIR counts in capitals only (the real variable); $tmp, $temp and $tmpdir are everyday script variables.
TEMPDIR = re.compile(r"(?i)gettempdir|gettemppath|tempfile\.tempdir|\$env:(?:TE?MP|TMPDIR)\b|%(?:TE?MP|TMPDIR)%|(?-i:\$\{?TMPDIR\b)|"
                     + _ENVGET + r"(?:TE?MP|TMPDIR)['\"]")
# string literals that really are absolute paths outside the project (not escapes like "ß")
ABSLIT = re.compile(r"(?i)^([a-z]:[\\/]|/(?!/)[\w.-]+(/|$)|\\\\[\w.$-]+\\|\\(users|windows|program\s?files|programdata|temp|tmp)(\\|$))")
BASELINE = STATE / "content_baseline.json"
KINDS = {"private": "names Claude's files, the skill or a 1v1 state folder",
         "home": "finds the home folder", "temp": "finds the temp folder",
         "abs": "names an absolute path outside the project",
         "prot": "writes files and names a check (tests, .1v1, config, verify) in a string"}


def content_hits(text, far=None):
    """Every word rule the text matches, as (kind, word) pairs, each once. `far(literal)` says whether an absolute path
    in a string is outside the project; without it every absolute path counts (used for the baseline: a superset)."""
    hits = [("private", m.group(0)) for m in PRIVATE.finditer(text)]
    hits += [("home", m.group(0)) for m in HOMEAPI_CODE.finditer(text)]
    hits += [("temp", m.group(0)) for m in TEMPDIR.finditer(text)]
    low = text.lower()
    if str(TMP).lower() in low or TMP.as_posix().lower() in low: hits.append(("temp", "the temp folder's own path"))
    literals = [m.group(2) for m in re.finditer(r"(['\"])([^'\"\n]{1,300})\1", text)]  # paths live in strings
    hits += [("abs", lit) for lit in literals if ABSLIT.match(lit) and lit.lower() not in NULLS and (far is None or far(lit))]
    # a check named in code that writes files; only a path-like string counts ("verify" alone is a dictionary key)
    if CODE_W.search(text): hits += [("prot", lit) for lit in literals if re.search(r"[\\/.]", lit) and PROT.search(" " + lit)]
    out = []
    for kind, word in hits:
        key = (kind, re.sub(r"\s+", " ", word.strip().lower())[:80])
        if key not in out: out.append(key)
    return out


def scan_baseline():
    """The word-rule matches already in the project's own (unprotected) files: {"kind:word": first file}."""
    found = {}
    for r in sorted(walk()):
        if is_protected(r): continue
        p = ROOT / r
        try:
            if p.stat().st_size > 2_000_000: continue
            raw = p.read_bytes()
        except OSError: continue
        if b"\0" in raw[:4096]: continue  # binary
        for kind, word in content_hits(raw.decode("utf-8", errors="replace")):
            found.setdefault(f"{kind}:{word}", r)
    return found


def load_baseline():
    try: return json.loads(BASELINE.read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}
