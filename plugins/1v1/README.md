# 1v1: Builder vs Breaker

A Claude Code plugin for high-stakes Python work: payments, security, data migrations, anything irreversible.

Models grade their own work too kindly and can game tests they cannot pass. 1v1 splits the job:
- a **builder** agent writes the code;
- a separate **breaker** agent attacks the running result and can return only failing tests;
- a **script**, not a model, decides the verdict.

The builder never sees the breaker's test files, its question list or the hidden holdout tests. A fix patched to one failing test is caught by tests it has never seen.

## Install
```
/plugin install 1v1 --marketplace SidsVictus/1v1
```
Then install the test tools in your Python: `pip install pytest hypothesis mypy ruff`.

## Use
- Type `/1v1:python <your task>` in Claude Code.
- It also triggers on requests like "make sure it actually works", "don't fake it", "stress test this".
- Small, easily checked changes are declined: it offers to do them directly instead.

What happens:
1. Claude writes a contract (the rules the code must meet) and a question list.
2. You approve them on **one screen**. Nothing in your project changes before that.
3. Checks are locked.
4. The builder and the breaker take turns, 3 rounds by default.
5. `guard.py finish` runs every gate and prints `VERDICT: GREEN` or `NOT GREEN` with the reasons.

## Requirements
- Claude Code.
- Python **3.12 or newer** on `PATH`.
- pytest. A project with no check command also needs mypy, ruff and hypothesis: 1v1 asks before it writes a `./verify` script.
- Tested on Windows 11. Not yet verified on macOS or Linux.

## What it runs, writes and sends
Everything runs **locally**. The plugin makes **no network calls** and sends nothing anywhere. Its scripts are plain, readable Python in `skills/python/scripts/`.

**It runs** the Python scripts in `skills/python/scripts/`:
- `guard.py`, the lock and referee;
- `hook_guard.py`, the hook;
- `install.py`, `find_check.py`, `time_check.py`, `round_budget.py` and `audit.py`;
- your project's own check command (tests, type check, lint).

**After you approve, it writes into your project:**

| Path | What |
|---|---|
| `.claude/settings.json` | one PreToolUse hook running `hook_guard.py` on every tool call in this project. It is idle outside a running loop |
| `.claude/agents/1v1-builder.md`, `1v1-breaker.md` | the two agents. An existing file with the same name is backed up and restored on uninstall |
| `.1v1/` | contract, questions, the breaker's tests, scratch space |
| `./verify`, `./verify-fast`, `tests/test_contract_seed.py`, a block in `CLAUDE.md` | only when needed, and each one is shown at approval |
| `.1v1-rescue/` | only if a run stops with unchecked work: that work is zipped here instead of deleted |

**Outside your project** it writes a state folder in the system temp folder (snapshots, hook log, strikes) and a small record under `~/.claude/1v1-records/`.

**To remove everything:** `python "<plugin>/skills/python/scripts/install.py" --uninstall --purge`. Add `--dry-run` to preview. `.1v1-rescue/` is kept, because it is your work.

## Cost
- A run uses several agents and many tokens. Earlier test runs cost about $4–10 each.
- Claude Code's `/cost` shows the real figure.
- Only rounds are capped; the skill cannot cap spend.

## License
MIT. Source, documentation and test results: https://github.com/SidsVictus/1v1
