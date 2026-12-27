# Code rules

These are the rules for all code in this repo. A tool checks the ones a tool can check. A review checks the rest.

## What the tools check

`make check` runs all of these. A change is not done until it passes.

| Rule | Tool |
|---|---|
| Formatting | `ruff format` |
| Likely bugs, unused names, import order, outdated syntax | `ruff check` |
| No function with more than 10 branches | `ruff check` (rule C901) |
| A docstring on every module, public class and public function | `ruff check` (rules D100, D101, D103) |
| Types, in strict mode | `pyright` |
| `core` never imports `adapters` | Import Linter |
| Tests pass | `pytest` |

Do not switch a check off for a line or a file without a comment that says why.

## Names and folders

- File and folder names are short and lowercase. Use an underscore only when it helps reading.
- One idea per file, and the file is named after it. `event_log.py` is a good name. `utils.py` and `helpers.py` are not.
- A name says what the thing does. `retry_budget` is a good name. `mgr2` is not.
- Nothing in the repo uses numbering, ids or terms from private planning notes. This covers code, file names, comments, commit messages and pull requests.

## Public and internal names

- A name that starts with `_` is internal to its file. Nothing outside the file uses it.
- Each package lists what it offers in `__all__` in its `__init__.py`. Other packages import only those names.
- `core` imports `ports`. An adapter imports its own port and never another adapter. Only `app/main.py` builds adapters.
- Only plain data crosses a port. No object, error class or field name from a provider's library appears outside that provider's adapter. Example: the model adapter turns the provider's "overloaded" error into this repo's own failure value before it returns.

## Comments

- A comment says why, never what. The code already says what.
- Every file starts with a one-line docstring that says what the file is for.
- A port's docstring states what its callers can rely on. It is the short form of that port's contract.
- When code changes, its comments change in the same commit. A wrong comment is worse than none.
- No commented-out code. Delete it. Git keeps the old version.
- A `TODO` says what is missing and what would make it worth doing.

## Design

The whole design uses four building blocks. Use these, and add nothing else until the code asks for it.

- An interface is a `typing.Protocol` in `ports/`. An adapter is a class in `adapters/` that satisfies it. Adapters do not share code through a base class.
- Data that crosses a port is a frozen record of plain values that can be written as JSON.
- A failure that is expected is returned as a value. An exception means a bug.
- The clock and new ids are passed in. No code reads the time or makes a random id on its own, so a test can control both.

A new abstraction is added on its second real use, not its first.

## Keeping code simple

- A function does one job. If its description needs the word "and", split it.
- A function longer than about 40 lines needs a reason.
- No parameter that is a flag switching between two behaviours. Write two functions.
- No code for a case that cannot happen. No `try` that hides an error.
- Nothing is built for a future need. Build it when the need is real.
- A helper with one caller and one line goes back inline.

## Tests

- Each port has one set of contract tests. The same tests run against every adapter of that port, the fake included.
- A test must fail when the code is broken. Check this once by breaking the code on purpose.
- Never skip or weaken a test to make the checks pass.
- The default test run makes no network call and no model call.
- Tests use made-up data. No real message, trace or secret goes into a test or a fixture.

## Changes

- One self-contained change per pull request. Around 100 changed lines is a good size. Around 1,000 is too large to review well.
- A commit message says what changed and why, in plain words.
- On a pull request into `main`, GitHub skips a job that the changed files cannot change the result of. `scripts/jobs_needed.py` holds the rule. A push to `main` runs every job but the simulation, and a push to `next` runs every job.
- A pull request with another open one stacked on it runs no job. The one above holds its commits and its tests, so that one's run checks both, and a stack is merged from its top. GitHub shows the lower one's commit as `checked by`, pending, and never as passed. To check it alone, run its run again: `gh api -X POST repos/<owner>/<repo>/actions/runs/<run>/rerun`.

## How work reaches `main`

New work joins the branch `next`. `main` stays as it is until a gate.

### Joining `next`

The author of a change checks it, merges it and mends it. Nobody waits for GitHub or for anyone else.

1. Cut a branch from `next`, and keep it level with `next`. Make small joins often.
2. On the final commit, with the newest `next` merged in, run each check below that the change needs.
3. Run one code review, against `REVIEW.md`, and one security review. Every change gets both. Fix or answer everything they find, run again the checks the fixes touch, and do not run either review a second time. Nobody after the author runs them again.
4. Open a pull request into `next`. Say in it what was run, where, on which commit, and what the reviews found. Then merge it at once, with a merge commit.
5. GitHub runs every job on the push to `next`. When one fails, the author of the change that broke it fixes it as their next piece of work, or takes the change out with a revert if the fix is not quick. While one run goes, later pushes wait and share the next run, so look at the newest run that holds your commit.

| Check | Command | When |
|---|---|---|
| Format, lint, types, import rule, Python tests | `make check` | Always |
| Every write of the crash tables, and drawn stretches | `uv run pytest -q -n 4 -m sim tests/crash_table tests/service_table tests/sim --ignore tests/sim/test_determinism.py` | `src/lamplighter/` changed |
| The Mac app's portable code | `make mac-core-check`, which gets Swift by itself on Linux | `mac/`, `contract/` or `tests/owner_link/` changed |
| The Mac app's build and tests, and its link with the service | `make mac-check` and `make mac-link-check`, on a Mac | `mac/`, `contract/` or a file under `LINK` in `scripts/jobs_needed.py` changed |
| Screen tests, and the gallery's pictures | `make mac-ui-test`, for one part of the app with `SCREEN_TESTS` naming its classes, and `swift test` in `mac/Gallery`, on a Mac | A screen changed |
| The sandbox | `uv run pytest -q -m "sandbox and not crash"`, on a Mac | The sandbox changed |
| Tasks in containers, and the bench's check of its tasks | The pull request's run on GitHub, run again | A bench task, the bench or the container code changed |

- The checks that need a Mac take turns on one, in the queue that "Mac checks" in the README describes.
- The pull request's own run skips every job, since the push to `next` runs them all. GitHub shows its commit as `checked by`, pending, and never as passed. A check that could not be run elsewhere must pass on GitHub before the merge: run the pull request's run again and it runs its jobs.
- A check that passed for the author and fails on GitHub has failed. Find out why before the next join.
- Text that a model reads may join `next` before the owner has approved it. It cannot pass a gate without that.
- A change to `contract/owner_link/` is followed by `make records`. Each file there is one area. When two changes clash in the files that `make records` writes, merge the area's file and run it again.

### Passing a gate

A gate takes one commit of `next` and checks the whole app on it. `next` goes to `main` only through one.

1. Every job on GitHub is green on that commit, the simulation, the tasks in containers and the bench among them. So are the nightly checks and the sweep, which run by themselves on `main` only. Start them by hand on a branch at that commit: `nightly.yml` and `sweep.yml`.
2. The app is built and each new part is used by hand, on a store that already holds things made by other parts, never on an empty one.
3. The deep tests of what the app does have passed.
4. The parts are read together for security, where one meets another. The reviews each change had are not run again.
5. The owner has approved all new text that a model reads.
6. One pull request takes that commit to `main`, from a branch cut at it, with a merge commit.

Work does not stop for a gate: it goes on joining `next`, after the commit the gate took. Neither `main` nor `next` is ever rewritten.
