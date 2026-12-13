# Report

Written by the main session from the output of `onev1.py` and the two agents' returns. Save it as `.1v1/report.md` and show it to the person. Keep it short.

```markdown
# 1v1 report: <what was attacked>

## Result
<n> confirmed failures (<n> blocking, <n> minor). <n> hidden tests fail now.
No product code was changed. The tests are in `.1v1/breaker/`.

## Failures (each one failed twice when the script ran it)
| # | What goes wrong | Test | Severity | Enforces |
|---|---|---|---|---|
Blocking first. One plain line per failure, from the breaker's table. "Enforces" is the question ID or the promise.

## How to fix them (the builder's advice; nothing has been changed or run)
For each cause: the cause with file and line, the fix, what else it touches, the risk, the builder's confidence.
Then the order the builder recommends.

## Disputed
<tests the builder believes are wrong, with its reason, or "none">. These are for the person to judge.

## Beyond the tests
<weaknesses the builder saw that no test covers, or "none">

## Questions
| ID | Question | Outcome | Test | Evidence |
|---|---|---|---|---|
Every ID, the person's own questions first. A "cannot be tested" needs its reason.

## Not checked
- <what the breaker attempted and could not test, what was off limits, anything assumed>

## Integrity
- Changes outside `.1v1/` that the script undid: <the STRAY lines, or "none">
- Tests thrown out: <flaky or broken tests, or "none">
- Tests fingerprint: <from `onev1.py confirm`>

## Next
Fix the failures yourself or ask Claude to, in a normal session. Then run `/1v1:python verify`. It reruns these tests and the hidden ones, and says whether any test was edited.
```

Rules: write only what the script printed or an agent returned. Never write "fixed", "works" or "safe" about the code: this run changed nothing. Leaving out a failure, a thrown-out test or an undone change is not allowed.
