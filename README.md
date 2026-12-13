<p align="center">
  <img src="assets/banner.png" alt="1v1: Builder & Breaker for Claude Code" width="100%">
</p>

# 1v1: Builder & Breaker for Claude Code

**A breaker that proves each problem with a failing test, and a builder that only advises**

Sid ([@SidsVictus](https://github.com/SidsVictus)) · Skill version 2.0 · [Read the report (PDF)](1v1-documentation.pdf)

## Abstract

Claude builds well but checks its own work poorly. Left to grade itself, it tends to praise mediocre work, argue itself out of defects it has found, and report success on tasks it has not finished. 1v1 (Builder & Breaker) is a Claude Code skill that takes the checking away from the author of the code. A breaker agent attacks existing Python code and may hand back only failing tests. A short script runs every test twice and keeps only the failures that repeat, so each finding is proven and not merely asserted. A builder agent, which can neither write nor run anything, then advises how to fix each failure. You apply the fixes, and the script checks them against the breaker's tests and against hidden tests the fixer never saw.

The [report](1v1-documentation.pdf) reviews the public evidence behind this design and describes the skill in full.

> **Status of this work.** Versions 1.0 to 1.2 failed most of the author's tests. Those versions ran a full loop: the builder wrote the code, the breaker attacked it over several rounds, and a hook-based guard locked the checks and gave a verdict. Run against a single Claude session on the same tasks, that loop was not cost-efficient: when it ran in full it took several times the time and cost, and it did not produce a better result. It also ended with a NOT GREEN verdict each time, and in most runs it stopped before it had run in full. Sometimes the skill's own guard was too strict and stopped an honest builder, sometimes the round limit ended the loop before the builder had fixed what the breaker found, and once a test written at setup was itself wrong. Version 2.0 removes both the loop and the guard: the breaker attacks existing code first and the builder only advises. This new version has not yet been tested. The skill is not meant for ordinary Python tasks, which a single session handles at a fraction of the cost, and it has not yet been reviewed for security issues. Detailed results will follow further tests.

## Contents

1. [Overview](#1-overview)
2. [How a run works](#2-how-a-run-works)
3. [What keeps it honest](#3-what-keeps-it-honest)
4. [Install](#4-install)
5. [Use](#5-use)
6. [When to use it](#6-when-to-use-it)
7. [Limitations](#7-limitations)
8. [Reference](#8-reference)
9. [Citation](#citation) and [License](#license)

## 1. Overview

A single session usually does three jobs at once: finding what is wrong, proving it, and deciding how to fix it. 1v1 gives each job to a different party, and none of them can do another's.

| Role | Who | What they do |
|------|-----|--------------|
| **Breaker** | A separate helper Claude | Tries to make your code fail. It can only hand back proof: tests that fail. |
| **Script** (`onev1.py`) | One Python file | Runs every test twice and keeps only the failures that repeat. It undoes any change an agent made to your project, and later checks your fixes. |
| **Builder** | Another separate helper Claude | Reads the proven failures and advises how to fix each one. It has no tool that writes or runs anything. |
| **Main session** | The Claude you talk to | Writes the target, runs the script and writes the report. It writes no product code and judges nothing during a run. |
| **You** | | Agree the target, apply the fixes, and decide on any test the builder disputes. |

## 2. How a run works

1. **Gate.** The skill attacks code that exists and can be run. It declines small changes and offers to do them directly.
2. **Target.** The main session reads the code and writes a short target: what to attack, what the code promises, what matters most to you and what is off limits. You agree to it once.
3. **Breaker.** The breaker runs the code and attacks it, guided by the target and a list of sixteen general questions plus any you add. It writes failing tests in its own folder, and a second, hidden test for every serious failure.
4. **Confirm.** The script undoes any change outside the breaker's folder, runs every test twice and keeps only those that fail both times. Flaky and broken tests are thrown out and listed. The hidden tests are moved out of the project.
5. **Builder.** The builder reads the proven failures and gives, for each cause, the place in the code, the smallest fix, what else it touches, the risk and its confidence. It may dispute a test it believes is wrong.
6. **Report.** You get each proven failure in one line, the advice, the outcome of every question and what was not checked. No code was changed.
7. **Verify.** After you fix the code, `/1v1:python verify` reruns the breaker's tests, the hidden tests and your own tests, and shows whether any test was edited.

## 3. What keeps it honest

There is no hook and no lock. Nothing in a run asks a model to make a failing test pass, so nothing needs guarding. A few small checks remain.

- **Proof, not opinion.** A failure counts only if the script saw its test fail twice. A test that passes is not a finding.
- **Your code is left alone.** The builder has no tool that writes or runs. The script compares your project with a snapshot after each agent and puts back anything that was changed, added or deleted outside `.1v1/`.
- **Nothing is added to an agent's input.** Each agent is started with one fixed line, and its whole input is a file the script writes.
- **Fixes are checked against tests the fixer never saw.** The hidden tests are kept outside the project. A fix shaped to the visible tests fails them.
- **Edited tests show.** The script records a fingerprint of the tests and prints it again at verify.

These checks detect and undo. They do not prevent: see [Limitations](#7-limitations).

## 4. Install

```
/plugin install 1v1 --marketplace SidsVictus/1v1
```

Then `pip install pytest hypothesis`. Python 3.12 or newer is needed. The plugin ships its two agents, so there is nothing to set up in your project and no restart.

**By hand:** copy `plugins/1v1/skills/python` into `~/.claude/skills/` and invoke it with `/python`. Without the plugin the two agents are not installed, so the skill starts general-purpose agents with the same instructions.

## 5. Use

Type `/1v1:python` followed by what you want attacked, or say things like "break it", "is this hole-proof" or "stress test this".

After you have fixed what it found:

```
/1v1:python verify
```

A run adds a `.1v1/` folder to your project and one folder outside it. To remove both:

```
python <the skill folder>/scripts/onev1.py clean
```

## 6. When to use it

| Turn it on | Skip it |
|---|---|
| Code that handles money, access or data that cannot be recreated | Small, well-specified changes that are easy to check |
| Code a model wrote and tested by itself | New features that do not exist yet. The skill attacks code; it does not build it |
| Code about to ship, or about to be relied on by other code | Low-stakes scripts and prototypes |
| Cases where the breaker can run the code: tests, entry points, fuzzing | Code that cannot be run |

A separate verifier pays off when the task sits beyond what the current model does reliably alone. On code the model already gets right alone, a run adds cost and may add nothing.

## 7. Limitations

- **Version 2.0 has not been evaluated.** Versions 1.0 to 1.2 failed most of the author's tests against a single session (see the status note at the top). Whether a breaker-first run finds more than a single session would find by itself is not known.
- **The tests are a sample, not a proof.** A run that finds nothing does not show the code is correct.
- **The advice is untested.** The builder cannot run code, so its plan is reasoning from reading. Verification is what checks a fix.
- **The checks detect, they do not prevent.** The breaker runs code as your user. The script undoes changes inside the project, but it cannot undo an effect outside it, such as a call to a real service. Attack code that can touch real systems in a container or a separate account.
- **The hidden tests are out of sight, not secret.** An agent that set out to find them could.
- **It has not been reviewed for security.**
- **One setting.** Python projects in Claude Code, developed on Windows 11. The skill cannot measure or cap token spend: Claude Code's `/cost` shows the real figure.

## 8. Reference

| Command | What it does |
|---|---|
| `/1v1:python <what to attack>` | Starts a run: target, breaker, confirmation, builder, report. |
| `/1v1:python verify` | After your fixes: reruns the tests and the hidden tests and says whether any test was edited. |

The skill runs one script for you, `skills/python/scripts/onev1.py`, from your project root:

| Step | What it does |
|---|---|
| `onev1.py start` | Runs your own tests once, snapshots the project and writes the breaker's input. |
| `onev1.py confirm` | Undoes changes outside `.1v1/`, runs the breaker's tests twice, keeps the failures that repeat, moves the hidden tests out of the project and writes the builder's input. |
| `onev1.py check-clean` | After the builder: shows that nothing in the project changed, and undoes it if something did. |
| `onev1.py verify` | After your fixes: tests edited or not, failures fixed, hidden tests, your own tests. Prints `VERIFIED` only if all four are in order. |
| `onev1.py status` | What the last run found. |
| `onev1.py clean` | Removes `.1v1/` and everything kept outside the project. |

`scripts/selftest.py` tests the script in a throwaway project.

The earlier design, the full builder-vs-breaker loop with its guard, is kept in [`archive/full-loop-v1.2/`](archive/full-loop-v1.2/) for reference. It is not part of the plugin.

## Citation

```
@techreport{sid2026onevone,
  title  = {1v1: Builder and Breaker for Claude Code},
  author = {Sid},
  year   = {2026},
  note   = {Skill version 2.0},
  url    = {https://github.com/SidsVictus/1v1}
}
```

## License

MIT
