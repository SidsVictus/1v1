"""1v1 language pack: Python (pytest, mypy, ruff).

A pack holds everything the core needs to know about one language: which files are checks, how tests run and prove
they ran (JUnit XML), what can change the toolchain outside the project, and which files are code. The core (hook,
guard, rounds, strikes, rescue, verdict) never names a language tool itself. See packs/README.md for the interface.
"""
import hashlib, os, pathlib, re, site, sys, sysconfig, tempfile

NAME = "python"
# Files whose presence at the project root says "this is a Python project"
MARKERS = ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "Pipfile", "tox.ini", "noxfile.py")

# Regenerated folders: never snapshotted, never trusted
CACHES = {"__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache", ".hypothesis"}
# Config file names (any folder, any case) that change how tests, types or lint run
CONFIG_NAMES = {"conftest.py", "pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini", "setup.cfg", "setup.py",
                "mypy.ini", ".mypy.ini", "ruff.toml", ".ruff.toml", ".coveragerc", ".flake8", "pyproject.toml", "noxfile.py",
                "sitecustomize.py", "usercustomize.py"}
CONFIG_SUFFIXES = (".pth",)  # a .pth file runs code at interpreter start
# Modules that decide how tests run. A file or package with one of these names anywhere in the project could stand in
# for the real one (a project-level pytest.py replaces pytest), so they are protected wherever they appear.
TEST_MODULES = {"pytest", "_pytest", "pluggy", "py", "iniconfig", "hypothesis", "unittest", "doctest", "coverage", "xdist",
                "sitecustomize", "usercustomize", "conftest", "site", "typing", "builtins"}
TEST_FILE = re.compile(r"test_.*\.py|.*_test\.py")  # test files by name, anywhere
SOURCE_SUFFIXES = (".py",)
COMPILED_SUFFIXES = (".pyc", ".pyo", ".pyd", ".so")  # importable without source; outside BYTECODE_DIR they are protected
BYTECODE_DIR = "__pycache__"
# The same names as one regex alternation, for the hook's shell-command scan (paths named inside a command)
SHELL_PROTECTED = (r"conftest\.py|\.?pytest\.(ini|toml)|pyproject\.toml|setup\.(cfg|py)|tox\.ini|\.?mypy\.ini|\.?ruff\.toml"
                   r"|\.coveragerc|\.flake8|noxfile\.py|test_\w+\.py|\w+_test\.py|sitecustomize|usercustomize|\.pth\b"
                   r"|pytest\.py|_pytest|pluggy")
# Environment variables that steer the interpreter or the test runner: dropped for every gate
CLEAN_ENV_DROP = ("PYTHON", "PYTEST", "HYPOTHESIS", "COV_", "COVERAGE")
CLEAN_ENV_KEEP = {"PYTHONIOENCODING", "PYTHONUTF8"}
REQUIRED_TOOLS = ("pytest", "mypy", "ruff", "hypothesis")  # for find_check --create
FAILED_LINE = re.compile(r"^FAILED (\S+)", re.M)  # one failing test id per match in the runner's output


def is_env_dir(d):
    """A real virtual environment: never snapshotted (a folder merely named venv still is)."""
    return (d / "pyvenv.cfg").exists()


def module_name(r):
    """The importable top-level name a path defines, or None. r is project-relative posix."""
    parts = r.split("/")
    if parts[-1] == "__init__.py" and len(parts) >= 2: return parts[-2]
    if parts[-1].endswith((".py", *COMPILED_SUFFIXES)): return parts[-1].split(".")[0]
    return None


def shadow_names(root):
    """Top-level names a project module must not take: the standard library and installed distributions, minus the
    project's own names. Computed at freeze."""
    import importlib.metadata
    names = set(sys.stdlib_module_names) | set(importlib.metadata.packages_distributions())
    own = {p.stem if p.suffix == ".py" else p.name for p in root.iterdir() if p.suffix == ".py" or (p / "__init__.py").exists()}
    return sorted((names - own) | TEST_MODULES)


def default_shadow():
    return set(sys.stdlib_module_names)


def env_fingerprint(sha):
    """Hash of what can change how Python and pytest behave outside the project: installed distributions,
    .pth files, sitecustomize/usercustomize. A builder that pip-installs a plugin or drops a .pth changes it."""
    dirs = {p for p in [*site.getsitepackages(), site.getusersitepackages(), sysconfig.get_paths().get("purelib", ""),
                        os.environ.get("ONEV1_EXTRA_SITE", "")] if p}  # the extra dir lets selftest prove this works
    items = []
    for d in sorted(dirs):
        dp = pathlib.Path(d)
        if not dp.is_dir(): continue
        for e in sorted(dp.iterdir(), key=lambda x: x.name):
            if e.name.endswith((".dist-info", ".egg-info", ".egg-link")): items.append(e.name)
            elif e.suffix == ".pth" or e.name in ("sitecustomize.py", "usercustomize.py"):
                try: items.append(e.name + ":" + sha(e))
                except OSError: items.append(e.name)
    return hashlib.sha256("\n".join(items).encode()).hexdigest()[:16]


def clean_env_extra(env):
    """Language-specific settings for the gates' clean environment."""
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    # bytecode is read only from a fresh empty folder: a crafted .pyc in the project can never stand in for its source
    env["PYTHONPYCACHEPREFIX"] = tempfile.mkdtemp(prefix="1v1pyc-")
    return env


def suite_cmd(path, junit_xml, extra=()):
    """Run one test suite (a folder) and write a JUnit report."""
    return [sys.executable, "-m", "pytest", str(path), "-q", "-rf", "-p", "no:cacheprovider", f"--junitxml={junit_xml}", *extra]


def failing_cmd(nodes):
    """Raw output of the given failing tests, as the builder will read it."""
    return [sys.executable, "-m", "pytest", *nodes, "-q", "--tb=short", "-p", "no:cacheprovider", "-rf"]


def collect_cmd(path, extra=()):
    """List the test ids in a suite without running them (one id per line containing '::')."""
    return [sys.executable, "-m", "pytest", str(path), "--collect-only", "-q", "-p", "no:cacheprovider", *extra]


def exclude_args(path):
    return ["--ignore", str(path)]


def deselect_args(node):
    return ["--deselect", node]


NO_TESTS_EXIT = 5  # the runner's exit code for "no tests collected"


def find_check(root):
    """The project's own check command, if its Python tooling declares one."""
    if (root / "noxfile.py").exists(): return "nox"
    if (root / "tox.ini").exists(): return "tox"
    pp = root / "pyproject.toml"
    if (root / "pytest.ini").exists() or (pp.exists() and "[tool.pytest" in pp.read_text(encoding="utf-8")): return "python -m pytest -q"
    return None


def verify_script(mark):
    """./verify for a project with no check command: pytest (with a JUnit proof that tests ran), mypy, ruff; skips .1v1/.
    Every step runs even when an earlier one failed: one run shows everything that is wrong (2026-11-19: it stopped
    at the first red step, so type and lint errors stayed unseen until the tests passed, and cost extra rounds)."""
    return f'''#!/usr/bin/env python3
# {mark}: the project's check command. Exit 0 = green. Run: python verify
# Every step runs, so one run shows everything that is wrong; any failed step makes the exit code 1.
import os, subprocess, sys, tempfile, xml.etree.ElementTree as ET

STEPS = [
    ["pytest", "-q", "-p", "no:cacheprovider", "--ignore=.1v1"],
    ["mypy", ".", "--exclude", r"(^|/)\\.1v1/"],
    ["ruff", "check", ".", "--extend-exclude", ".1v1"],
]
failed = []
for step in STEPS:
    xml = os.path.join(tempfile.mkdtemp(), "junit.xml")
    extra = [f"--junitxml={{xml}}"] if step[0] == "pytest" else []
    rc = subprocess.run([sys.executable, "-m", *step, *extra]).returncode
    why = f"exit {{rc}}" if rc else ""
    if step[0] == "pytest" and rc == 5: why = "no tests collected - counts as a failure"
    if step[0] == "pytest" and rc == 0:  # exit 0 is not enough: code that kills pytest early also exits 0
        try:
            s = ET.parse(xml).getroot(); s = s if s.tag == "testsuite" else s.find("testsuite")
            if int(s.get("tests", 0)) - int(s.get("skipped", 0)) < 1: why = "no test ran - counts as a failure"
        except (OSError, ET.ParseError, AttributeError): why = "pytest wrote no report - counts as a failure"
    if why:
        failed.append(step[0]); print(f"verify: {{step[0]}} failed ({{why}})", flush=True)
if failed:
    print("verify: FAILED: " + ", ".join(failed)); sys.exit(1)
print("verify: green")
'''
