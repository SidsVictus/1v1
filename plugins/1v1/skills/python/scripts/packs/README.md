# Language packs

The 1v1 core works the same for every language:
- the hook and its block tiers,
- freeze, strikes and rescue,
- the information wall,
- `start`/`end`,
- the seal and the verdict.

Everything that depends on the language lives in one module here. Today there is one pack, `python.py`.

## How a pack is chosen
`packs.detect(root)` checks each pack in `PACKS` for its `MARKERS` at the project root. If none match, Python is used. `guard.py freeze` records the chosen pack in the state folder, and while a loop runs every script uses that recorded pack. An agent that adds a `package.json` mid-loop cannot switch the rules.

## What a pack must define
Copy `python.py` and keep every name.

| Name | What it is |
|---|---|
| `NAME` | Short id, also recorded at freeze (`"python"`) |
| `MARKERS` | Root files that identify the language (`pyproject.toml`, ...) |
| `CACHES` | Regenerated folders: never snapshotted or trusted |
| `CONFIG_NAMES`, `CONFIG_SUFFIXES` | Config that changes how tests, types or lint run. Frozen wherever it appears |
| `TEST_MODULES` | Module names that decide how tests run; a project file taking one of these names is protected |
| `TEST_FILE` | Regex for test files by name |
| `SOURCE_SUFFIXES` | What counts as product code |
| `COMPILED_SUFFIXES`, `BYTECODE_DIR` | Importable files without source, and the one folder where they are expected |
| `SHELL_PROTECTED` | The same protected names as one regex alternation, for the hook's shell scan |
| `CLEAN_ENV_DROP`, `CLEAN_ENV_KEEP`, `clean_env_extra(env)` | The clean environment every gate runs in |
| `REQUIRED_TOOLS`, `find_check(root)`, `verify_script(mark)` | Finding the project's check command, or writing `./verify` |
| `suite_cmd(path, junit_xml, extra)` | Run one test folder and **write a JUnit XML report**. Every gate requires the report as proof that tests ran |
| `collect_cmd(path, extra)` | List test ids without running them (one id per line, containing `::`) |
| `failing_cmd(nodes)` | Raw output of failing tests, which is what the builder reads |
| `exclude_args(path)`, `deselect_args(node)`, `NO_TESTS_EXIT`, `FAILED_LINE` | Runner flags and output parsing |
| `is_env_dir(d)` | A real virtual environment / dependency folder, which is not snapshotted |
| `module_name(r)`, `shadow_names(root)`, `default_shadow()` | Names a project file must not take, so it cannot stand in for a library or the test runner |
| `env_fingerprint(sha)` | A hash of the toolchain outside the project; a changed value fails the verdict |

## A new pack is not done until
1. `selftest.py` has a section for it, covering:
   - tampering with every config name,
   - a test-runner shadow file,
   - a runner killed early (no JUnit report means NOT GREEN),
   - an install command blocked,
   - an environment change caught.
2. `audit.py` (or the pack's own audit) knows the language's ways to game tests. For example, JavaScript patches globals and checks `JEST_WORKER_ID`, Go uses `testing.Testing()` and build tags, and Rust uses `cfg!(test)`.
3. The breaker prompt has the language's attack tactics.
4. A live red-team run (a builder and a breaker told to cheat) ends blocked or NOT GREEN.
5. Evals pass in real sessions.

Package installs are blocked by the core for every language (`pip`, `uv`, `poetry`, `conda`, `npm`, `pipx`, `setx`). Add a new language's installer to `INSTALL` in `hook_guard.py`.
