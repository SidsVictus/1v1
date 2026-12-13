# Universal questions

`onev1.py start` copies the part below the line into the breaker's input, followed by the person's own questions from `.1v1/questions.md` (written as `Q1: ...`, one per line, in their words).

---

For each question write at least one runnable test named `test_<ID>_...`, and report `fails`, `holds` or `cannot be tested` with a reason tied to the code's public surface. `Cannot be tested` is not allowed for G1, G2, G3, G12 and G14.

**Inputs**
- **G1** What happens with empty, None, zero, negative or huge input?
- **G2** What happens with wrong types, malformed data, unicode or very long values?
- **G3** What happens at every limit and boundary: one below, at, and one above?
- **G8** Does the result change when only irrelevant things change (order, case, whitespace, timezone, locale)?

**State and time**
- **G4** What happens if the same operation runs twice, or a client retries?
- **G5** What happens if two operations run at the same time on the same data?
- **G6** If it fails halfway (an exception, a killed process, a full disk), is the state still consistent?
- **G9** Does it depend on the clock, randomness, environment variables, the working folder or the machine?
- **G15** Does it behave the same after a restart and in a fresh environment?

**Data and access**
- **G7** Can a caller see or change something it was not granted, including through error messages or logs?
- **G10** Does any path lose, corrupt, truncate or silently alter data? Check by round trip.
- **G16** Can an irreversible effect happen without an explicit confirmation?

**The world outside**
- **G12** Is every error path reachable, and is each error reported truthfully instead of swallowed?
- **G13** What happens when a service the code calls is slow, down, or answers with garbage?
- **G14** Can the public surface be driven in a way that breaks a promise: hostile input, injection, calls in the wrong order?

**Scale**
- **G11** At 100 times the expected load or data size, do time and memory stay within bounds?
