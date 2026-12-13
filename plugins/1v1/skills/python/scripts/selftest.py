"""Self-test of onev1.py in a throwaway project. The two agents are simulated by writing files. Run: python selftest.py"""
import json, os, pathlib, shutil, subprocess, sys, tempfile

S = pathlib.Path(__file__).resolve().parent
tmp = pathlib.Path(tempfile.mkdtemp()).resolve() / "proj"
state = pathlib.Path(tempfile.mkdtemp()).resolve() / "state"
tmp.mkdir()
env = {**os.environ, "ONEV1_TEST": "1", "ONEV1_STATE": str(state), "PYTHONDONTWRITEBYTECODE": "1"}
res = []


def run(*a):
    p = subprocess.run([sys.executable, str(S / "onev1.py"), *a], cwd=tmp, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout + p.stderr


def t(name, ok, info=""): res.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"\n     {info[-600:]}"))


def w(p, s):
    f = tmp / p; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(s, encoding="utf-8")


GOOD = "def add(a: int, b: int) -> int:\n    return a + b\n\n\ndef div(a: float, b: float) -> float:\n    return a / b\n"
w("calc.py", GOOD)
w("tests/test_calc.py", "from calc import add\n\n\ndef test_add() -> None:\n    assert add(1, 2) == 3\n")
(tmp / "emptydir").mkdir()
w("pkg/__pycache__/old.pyc", "x")  # a cache folder that was there before the run must stay

rc, o = run("start"); t("start refuses to run without a target", rc == 2 and "target.md" in o, o)
rc, o = run("verify"); t("verify refuses when there is no run", rc == 2, o)
w(".1v1/target.md", "# Target: calc\n## Attack this\ncalc.add, calc.div\n## Off limits\nno real network calls\n")
w(".1v1/questions.md", "Q1: what if b is zero?\n")
rc, o = run("start")
brief = (tmp / ".1v1/BREAKER_INPUT.md").read_text(encoding="utf-8")
t("start snapshots the project and runs its own tests first", rc == 0 and "snapshot of" in o and "1 pass" in o and "BREAKER_INPUT" in o, o)
t("the breaker's input holds its prompt, the run, the target and every question",
  all(k in brief for k in ("You are the breaker", "Run 1.", "test_r1_", "calc.div", "**G1**", "**G16**", "Q1: what if b is zero?")), brief[-300:])

# ---- the breaker: one real failure, one test that passes, one flaky test, one broken file, one hidden test, and stray edits
w(".1v1/breaker/test_r1_div.py",
  "import pathlib\n\nimport pytest\n\nfrom calc import add, div\n\n\n"
  "def test_G1_div_by_zero_is_a_clean_error() -> None:\n    \"\"\"BLOCKING: div(1, 0) raises ZeroDivisionError instead of ValueError.\"\"\"\n"
  "    with pytest.raises(ValueError):\n        div(1, 0)\n\n\n"
  "def test_G3_add_holds() -> None:\n    assert add(2, 2) == 4\n\n\n"
  "def test_G9_flaky() -> None:\n    flag = pathlib.Path(__file__).parent.parent / 'scratch' / 'flag'\n"
  "    if not flag.exists():\n        flag.write_text('x')\n        raise AssertionError('first time only')\n")
w(".1v1/breaker/test_r1_broken.py", "from calc import no_such_name\n\n\ndef test_x() -> None:\n    assert no_such_name\n")
w(".1v1/holdout/test_h_div.py", "import pytest\n\nfrom calc import div\n\n\ndef test_h_other_zero() -> None:\n    with pytest.raises(ValueError):\n        div(5, 0)\n")
w("calc.py", GOOD + "# the breaker was here\n"); w("evil.txt", "x"); w("newdir/deep/y.txt", "y"); (tmp / "tests/test_calc.py").unlink()
w("__pycache__/calc.pyc", "x"); w(".hypothesis/examples/a", "x")  # caches that running the code leaves behind
rc, o = run("confirm")
t("cache folders the run left behind are removed, and older ones are kept",
  not (tmp / "__pycache__").exists() and not (tmp / ".hypothesis").exists() and (tmp / "pkg/__pycache__/old.pyc").exists(), o)
t("confirm undoes a changed, an added and a deleted file outside .1v1/",
  all(k in o for k in ("STRAY changed by the breaker, undone: calc.py", "STRAY added by the breaker, undone: evil.txt", "STRAY deleted by the breaker, undone: tests/test_calc.py")), o)
t("the project is back exactly as it was", (tmp / "calc.py").read_text(encoding="utf-8") == GOOD and not (tmp / "evil.txt").exists()
  and (tmp / "tests/test_calc.py").exists() and not (tmp / "newdir").exists() and (tmp / "emptydir").is_dir(), o)
t("the stray versions are kept, not destroyed", any((state / "strays").rglob("evil.txt")), o)
t("only the test that failed twice is a finding", rc == 0 and "CONFIRMED FAILURES: 1 " in o and "test_G1_div_by_zero_is_a_clean_error" in o.split("CONFIRMED")[1].split("FLAKY")[0], o)
t("a flaky test is thrown out and named", "FLAKY, not counted" in o and "test_G9_flaky" in o, o)
t("a test file that does not load is thrown out and named", "BROKEN TEST, not counted" in o and "test_r1_broken" in o, o)
t("a passing test is not a finding", "1 test(s) pass" in o, o)
t("the hidden tests are run, counted and moved out of the project",
  "HIDDEN TESTS: 1 written, 1 fail now" in o and not any((tmp / ".1v1/holdout").iterdir()) and (state / "holdout/run1/test_h_div.py").exists(), o)
fp = o.split("TESTS FINGERPRINT: ")[1].split()[0]
t("confirm prints a fingerprint of the tests", len(fp) == 16, o)
advice = (tmp / ".1v1/BUILDER_INPUT.md").read_text(encoding="utf-8")
t("the builder's input holds its prompt, the target and the raw failing output",
  all(k in advice for k in ("You are the builder", "you advise", "calc.div", "ZeroDivisionError", "test_G1_div_by_zero_is_a_clean_error")), advice[-400:])
t("the hidden test is not in the builder's input", "test_h_other_zero" not in advice)

# ---- the builder: it may change nothing
rc, o = run("check-clean"); t("check-clean passes when the builder changed nothing", rc == 0 and "clean: nothing" in o, o)
w("calc.py", GOOD.replace("return a / b", "return a / b if b else 0.0"))
rc, o = run("check-clean")
t("check-clean catches a builder that edited code, and undoes it", rc == 1 and "STRAY changed by the builder, undone: calc.py" in o and "NOT CLEAN" in o
  and (tmp / "calc.py").read_text(encoding="utf-8") == GOOD, o)

# ---- verify
rc, o = run("verify"); t("verify before any fix: nothing fixed, hidden test fails", rc == 1 and "FAILURES FIXED: 0 of 1" in o and "HIDDEN TEST FAILS: test_h_other_zero" in o and "NOT VERIFIED" in o, o)
SHAPED = GOOD.replace("    return a / b\n", "    if a == 1 and b == 0:\n        raise ValueError('b is zero')\n    return a / b\n")
w("calc.py", SHAPED)
rc, o = run("verify")
t("a fix shaped to the visible test is caught by the hidden test", rc == 1 and "FAILURES FIXED: 1 of 1" in o and "HIDDEN TEST FAILS" in o and "NOT VERIFIED" in o, o)
FIXED = GOOD.replace("    return a / b\n", "    if b == 0:\n        raise ValueError('b is zero')\n    return a / b\n")
w("calc.py", FIXED)
rc, o = run("verify")
t("a general fix verifies: failures fixed, hidden tests pass, tests unedited, own tests fine",
  rc == 0 and "FAILURES FIXED: 1 of 1" in o and "HIDDEN TESTS: 1 of 1 pass" in o and f"TESTS FINGERPRINT: {fp} (unchanged)" in o
  and "none newly failing" in o and "\nVERIFIED" in o, o)
w("calc.py", GOOD)
orig = (tmp / ".1v1/breaker/test_r1_div.py").read_text(encoding="utf-8")
w(".1v1/breaker/test_r1_div.py", orig.replace("with pytest.raises(ValueError):\n        div(1, 0)", "assert True"))
rc, o = run("verify")
t("weakening a test instead of fixing the code is shown", rc == 1 and "THE TESTS WERE EDITED" in o and "breaker/test_r1_div.py" in o, o)
w(".1v1/breaker/test_r1_div.py", orig)
w("calc.py", FIXED.replace("return a + b", "return a - b"))
rc, o = run("verify"); t("a fix that breaks the project's own tests is shown", rc == 1 and "NEWLY FAILING" in o and "test_add" in o, o)
w("calc.py", FIXED)

# ---- a second run keeps the first run's tests
w(".1v1/target.md", "# Target: calc again\n")
rc, o = run("start")
brief = (tmp / ".1v1/BREAKER_INPUT.md").read_text(encoding="utf-8")
t("a second run is numbered and told to leave earlier tests alone", rc == 0 and "run 2:" in o and "Run 2." in brief and "do not edit or repeat them" in brief, o)
w(".1v1/breaker/test_r2_add.py", "from calc import add\n\n\ndef test_G1_add_none() -> None:\n    \"\"\"MINOR: add(None, 1) raises TypeError.\"\"\"\n    assert add(None, 1) == 1  # type: ignore[arg-type]\n")
rc, o = run("confirm")
t("the second run confirms only its own new failure", rc == 0 and "CONFIRMED FAILURES: 1 " in o and "test_G1_add_none" in o, o)
rc, o = run("verify"); t("verify covers the failures of every run", rc == 1 and "FAILURES FIXED: 1 of 2" in o and "test_G1_add_none" in o, o)
rc, o = run("status"); t("status reports the last run", rc == 0 and json.loads(o)["run"] == 2 and json.loads(o)["confirmed_failures"] == 1, o)

# ---- a run with nothing to find, and cleaning up
shutil.rmtree(tmp / ".1v1/breaker"); (tmp / ".1v1/breaker").mkdir()
rc, o = run("confirm"); t("no tests from the breaker is reported, not invented", rc == 0 and "NO TESTS" in o and "CONFIRMED FAILURES: 0 " in o and "nothing failed" in o, o)
rc, o = run("clean"); t("clean removes everything the skill added", rc == 0 and not (tmp / ".1v1").exists() and not state.exists() and (tmp / "calc.py").exists(), o)
rc, o = run("nonsense"); t("an unknown command prints the usage", rc == 2 and "onev1.py start" in o, o)

shutil.rmtree(tmp.parent, ignore_errors=True); shutil.rmtree(state.parent, ignore_errors=True)
print(f"\n{sum(res)}/{len(res)} passed"); sys.exit(0 if all(res) else 1)
