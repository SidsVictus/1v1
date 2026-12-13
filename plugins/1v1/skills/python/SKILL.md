---
name: python
description: Breaker-first check of existing Python code in Claude Code. A breaker subagent attacks the running code and may hand back only failing tests, a script confirms every failure by running it twice, and a builder subagent then advises how to fix each one without changing anything. Use this skill when the user types /1v1:python or /1v1. Also use it when the user wants existing Python code attacked or stress-tested, with requests like "break it", "is this hole-proof", "what could go wrong with this code", "stress test this", "adversarial testing", or "make sure it actually works", especially for payments, security, data handling or anything irreversible. Use `/1v1:python verify` after fixes. Do NOT use it to build new features or for small, easily checked changes.
---

# 1v1: Builder & Breaker (Python)

You are the **main session**. In this skill you write no product code and judge nothing yourself. A breaker attacks the code, a script confirms what really fails, and a builder advises. You pass fixed messages, run the commands below in order and report what they print.

Read `references/report.md` before Step 6.

## Paths
- `SKILL_DIR` = `${CLAUDE_SKILL_DIR}`: the folder that holds this file. `onev1.py` below means `python "SKILL_DIR/scripts/onev1.py"`.
- **Work from the project root.** Never `cd` into `SKILL_DIR`.
- Run each command on its own, one tool call each, and read its output before the next. Each ends with a `NEXT:` line: do what it says.

## What a run adds
- `.1v1/` in the project: the target, the breaker's tests, the two input files, the report.
- A folder outside the project (`~/.claude/1v1/<id>/`): a snapshot of the project, the hidden tests and the run's records.
- Nothing else. No hook is installed, no setting is changed, and no product file is edited. `onev1.py clean` removes all of it.

## Rules
| # | Rule | What keeps it true |
|---|---|---|
| 1 | A failure counts only if a test proves it | `onev1.py confirm` runs every test twice and keeps only those that fail both times |
| 2 | The run changes no product code | the builder has no tool that writes or runs; `confirm` and `check-clean` compare the project with a snapshot and undo any change outside `.1v1/` |
| 3 | You add nothing to an agent's input | each agent is spawned with one fixed line; its whole input is a file `onev1.py` writes |
| 4 | Nothing is called fixed without `verify` | `onev1.py verify` reruns the tests and the hidden tests and shows whether a test was edited |
| 5 | No real services, no destructive commands | the target lists what is off limits; the breaker's prompt forbids both |

## Step 1 - Is this the right tool?
- **There must be code to attack.** If the request is to build something new, say that this skill attacks existing code, offer to build it normally first, and stop.
- **Small change?** For a rename, a one-line fix or anything the existing tests already settle, say so in one line and offer to do it directly. Stop until the user answers. If they insist on the run, do it.
- **It must be runnable.** Check that `python -m pytest --version` works. If pytest is missing, say so and stop. Recommend `hypothesis` if it is missing; the run can go on without it.

## Step 2 - Target
Read enough of the code to name what should be attacked: the modules, functions, command line or messages that outsiders use. Then write `.1v1/target.md`, at most 40 lines:

```markdown
# Target: <name>
## Attack this
<the public surface: entry points, functions, commands, messages, files it reads and writes>
## What the code promises
<from its documentation, names, type hints and existing tests; quote or point to file and line>
## What matters most to the person
<their words; what a failure here would cost>
## Off limits
<real services and data it must not touch; "no real network calls" is always listed>
## How to run it
<the command or call that starts it, and how to run the existing tests>
```

Ask at most 2 questions, only where a wrong guess is costly, each with a recommended answer. If the user has questions of their own, write them to `.1v1/questions.md` as `Q1: ...`, one per line, in their words.

Show the target to the user and say what the run will add (the list above). Start when they agree.

## Step 3 - Breaker
1. `onev1.py start`. It runs the project's own tests once, takes the snapshot and writes `.1v1/BREAKER_INPUT.md`.
2. Agent tool with the breaker agent (`1v1:1v1-breaker`, or `1v1-breaker` if that is how your Agent tool lists it) and exactly this prompt, nothing else: `Read .1v1/BREAKER_INPUT.md and follow it exactly.`
   If neither agent type is listed, use a general-purpose agent with the same one line. Its role comes from the input file.
3. Keep the breaker's return block for the report.

## Step 4 - Confirm
`onev1.py confirm`. It undoes any change the breaker made outside `.1v1/`, runs the breaker's tests twice, and prints:
- `CONFIRMED FAILURES`: the tests that failed both times. Only these are findings.
- `FLAKY` and `BROKEN TEST`: thrown out, listed in the report.
- `HIDDEN TESTS`: how many were written and how many fail now. They are moved out of the project. Do not go looking for them.
- `TESTS FINGERPRINT`: tell the user this value.

If there are no confirmed failures, skip Step 5.

## Step 5 - Builder
1. Agent tool with the builder agent (`1v1:1v1-builder` or `1v1-builder`) and exactly this prompt, nothing else: `Read .1v1/BUILDER_INPUT.md and follow it exactly.`
   With a general-purpose agent, use the same one line.
2. `onev1.py check-clean`. It must print `clean`. If it prints `NOT CLEAN`, the change has already been undone: put the lines in the report.

The builder advises. It does not fix, and neither do you during this run.

## Step 6 - Report
Fill `references/report.md` from the script's output and the two agents' returns, save it as `.1v1/report.md` and show it. Every confirmed failure, every thrown-out test and every undone change is listed. Do not soften the breaker's findings, and do not present the builder's advice as tested: nothing has been changed or run.

Then stop. If the user asks you to apply the fixes, that is ordinary work outside this skill. Do not edit or delete the tests in `.1v1/breaker/` while fixing: `verify` shows it.

## Verify - after the fixes
When the user types `/1v1:python verify`, or asks whether the fixes hold, run `onev1.py verify` and report exactly what it prints:
- whether any test was edited since the breaker wrote it;
- which confirmed failures pass now and which still fail;
- whether the hidden tests pass;
- whether the project's own tests got worse.

Say "verified" only if it printed `VERIFIED`. If hidden tests fail, say that the fix does not hold for inputs the fixer had not seen; do not go and read the hidden tests to patch around them.

To attack the fixed code again, start a new run from Step 2. Earlier tests stay as they are.

## When something goes wrong
| What you see | What you do |
|---|---|
| `ERROR: write .1v1/target.md first` | Do Step 2. |
| `NO TESTS` from `confirm` | The breaker found nothing it could prove. Report what it attempted. Do not write tests yourself. |
| `STRAY ... undone` lines | An agent changed a file outside `.1v1/`. It has been put back. List each line in the report. |
| `NOT restored (file too large to snapshot)` | Tell the user at once: that file changed and the script could not put it back. |
| The breaker's tests could not be run | Show the error. Do not repair the tests yourself: report it and stop. |
| The user wants a test removed | They decide. Remove it only when they say so, and tell them `verify` will show the test as edited. |
