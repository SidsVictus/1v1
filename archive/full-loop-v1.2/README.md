# Archived: the full builder-vs-breaker loop (versions 1.0 to 1.2)

This folder holds the earlier design of 1v1, kept for reference. It is not part of the plugin and is not loaded by Claude Code.

In that design the builder wrote the code, the breaker attacked it over several rounds, and a hook-based guard locked the checks and decided a GREEN or NOT GREEN verdict. Version 2.0 replaced it with a breaker-first flow in which the builder only advises and no hook is needed.

- `python/SKILL.md`: the instructions for the loop.
- `python/scripts/`: the guard, the hook and their self-test.
- `python/TESTING.md`: the test log for the loop.

To use it again, copy `python/` into `plugins/1v1/skills/` under a folder name of its own.
