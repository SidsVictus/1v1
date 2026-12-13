# 1v1: Builder & Breaker

A Claude Code plugin that attacks existing Python code before you rely on it: payments, security, data handling, anything where a hidden defect is expensive.

Models grade their own work too kindly. 1v1 (Builder & Breaker) gives the checking to someone else:
- a **breaker** agent attacks your running code and can hand back only failing tests;
- a **script**, not a model, runs every test twice and keeps only the failures that repeat;
- a **builder** agent then advises how to fix each one. It cannot write or run anything.

Your code is not changed by a run. You apply the fixes, and the script checks them against the breaker's tests and against hidden tests the fixer never saw.

**Status.** Versions 1.0 to 1.2, a full build-and-attack loop with a hook-based guard, failed most of the author's tests against a single Claude session: the loop was not cost-efficient and usually ended NOT GREEN before it had run in full. Version 2.0 removes both the loop and the guard. This new version has not yet been tested. The plugin is not meant for ordinary Python tasks, and it has not yet been reviewed for security issues.

## Install
```
/plugin install 1v1 --marketplace SidsVictus/1v1
```
Then install the test tools in your Python: `pip install pytest hypothesis`.

The plugin ships its two agents. Nothing is installed into your project, and no restart is needed.

## Use
- Type `/1v1:python <what to attack>` in Claude Code.
- It also triggers on requests like "break it", "is this hole-proof", "stress test this".
- After you have fixed what it found, type `/1v1:python verify`.
- Small, easily checked changes are declined: it offers to do them directly instead.

What happens:
1. Claude reads the code and writes a short target: what to attack, what the code promises and what is off limits. You agree to it once.
2. The breaker attacks the running code and writes failing tests.
3. The script undoes any change outside `.1v1/`, runs every test twice and keeps the failures that repeat.
4. The builder advises a fix for each proven failure.
5. You get a report. No code was changed.
6. After your fixes, `verify` reruns the tests and the hidden tests and shows whether any test was edited.

## Requirements
- Claude Code.
- Python **3.12 or newer** on `PATH`, with pytest. Hypothesis is recommended.
- Developed on Windows 11. Not yet verified on macOS or Linux.

## What it runs, writes and sends
Everything runs **locally**. The plugin makes **no network calls** and sends nothing anywhere. Its one script is plain, readable Python: `skills/python/scripts/onev1.py`.

**It runs** that script, your project's own tests, and the tests the breaker writes. The breaker also runs your code to attack it, so keep real services and production data out of reach: the target lists what is off limits, but that rule is not enforced by code.

**It writes:**

| Path | What |
|---|---|
| `.1v1/` in your project | the target, the breaker's tests, each agent's input file and the report |
| `~/.claude/1v1/<id>/` | a snapshot of your project, the hidden tests and the run's records |

It installs no hook and changes no setting. If an agent changes a file outside `.1v1/`, the script puts it back from the snapshot and keeps the changed version aside.

**To remove everything:** `python "<plugin>/skills/python/scripts/onev1.py" clean`.

## Cost
- A run is one breaker pass and one advisory pass. There are no rounds.
- The skill cannot measure or cap token spend. Claude Code's `/cost` shows the real figure.

## License
MIT. Source and documentation: https://github.com/SidsVictus/1v1
