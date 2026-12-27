# Lamplighter

An always-on personal agent that runs on a Mac, written in Python. Claude writes the code and the author reads and reviews it, to learn how an agent harness works.

## Who writes what

- You write the code, including everything under `src/lamplighter/`, with its tests. You also write config, CI, scripts and docs. Do not stop to ask the author to type code.
- Be thorough. Run `make check`, see each new test fail once with the code broken on purpose, and run one code review against `REVIEW.md` and one security review, with each finding fixed or answered, before you call a change done.
- The author learns from reading the code, so write it to be read: plain names, small functions, and a comment wherever the reason is not obvious.

## Check your work

New work joins the branch `next`, not `main`. How it joins, and which checks it needs, is in `CONTRIBUTING.md` under "How work reaches `main`".

Run `make check` before you say a change is done, and show its output. It runs:

- `uv run ruff format --check .` for formatting. `uv run ruff format .` fixes it.
- `uv run ruff check .` for lint.
- `uv run pyright` for types.
- `uv run lint-imports` for the import rule.
- `uv run pytest -q` for tests. Run one file with `uv run pytest tests/test_setup.py`.

## Layout

- `src/lamplighter/ports/`: the interfaces the core calls. One file per interface.
- `src/lamplighter/adapters/`: code that talks to the outside world. Each adapter implements one port.
- `src/lamplighter/core/`: the agent's own logic. It imports `ports` and never `adapters`.
- `src/lamplighter/app/main.py`: the only place that builds adapters.
- `tests/`: tests. `tests/contract/` will hold one set of tests per port.

## Easy to get wrong

- Names say what a thing does. Never use numbering, ids or terms from private planning notes in code, file names, comments, commit messages or pull requests.
- No secret, real message or real trace goes into the repo, a test or a pull request. Use made-up data.
- Add nothing for a future need.

The full code rules and the review rules follow.

@CONTRIBUTING.md
@REVIEW.md
