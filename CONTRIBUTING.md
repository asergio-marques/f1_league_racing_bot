# Contributing

A Discord bot for F1 game league racing. This guide covers reporting an issue, how issues are
prioritised, running the tests, labelling a pull request, and cutting a release.

British English is used throughout, in prose and in identifiers alike (`colour`, `normalise`).

## Reporting an issue

Say what a league actually sees before saying where the code is. Several defects in this bot are
invisible from the code alone and only surface as a confused league manager, so an issue that
opens with a stack trace buries the part that matters.

A good issue carries:

- **What happens** — the behaviour, as a league experiences it.
- **How to reproduce** — the shortest path that gets there.
- **Where it is** — the function and file, once the above are clear.
- **Where else it could be** — whether another module could have the same fault, and what you found
  there. Saying that you have not looked is fine: whoever fixes it looks again.
- **Which rule it is about** — by its number, such as `COR-DIV-007`, where a specification under
  `docs/specs/` has one. Whoever finds the bot at odds with that rule later looks for the issue by
  the number, to learn that the bot is still to follow it. An issue that wants the rule itself changed
  says so under a **Rule to change** heading, and one about a case no rule covers says that none does.

Search the tracker for the same cause before opening one, closed issues included. The same fault in
several places is one issue that names them all, not one for each module.

Label every issue with `bug` (or `feature-request`, `question`, `documentation`), the module it
belongs to (`module-weather`, `module-signup`, `module-results`, `module-attendance`,
`module-image`, `module-stewarding`, `module-stats`, or `core` where no single module owns it,
the framework and `utils` included),
and one priority from below.

## Issue priorities

The question every level answers: **how much does a league lose, and can they get it back?**

### Four tests, applied in this order

1. **What survives?** Judge the state left behind, not the moment it happens. Something that
   cleans up after itself is not the same as something that persists.
2. **Does the league know?** Silence raises the level. A visible error, or a success message
   honest about what failed, lowers it. The worst case is a success message over a broken
   outcome.
3. **Can they put it right?** A command that recovers it lowers the level. Permanent loss, or
   loss that cannot be undone until the season ends, raises it.
4. **How do you get there?** A path a league walks every season raises it. A narrow combination,
   or something needing an API failure to bite, lowers it.

### The override, and its ceiling

**A stated rule broken is at least High, whatever the blast radius.** Rules exist so the rest of
the system can rely on them, and a rule that holds in most places is not a rule.

**A raise cannot carry a lesser impact into Critical.** Critical is reserved for damage to the
championship, for a league that cannot go on at all, and for the module-output rule. Silence and
irrecoverability raise a level within that ceiling — they do not lift a cosmetic or presentational
defect to the top. A forecast published at the wrong time is silent and cannot be put right, and
is still not Critical, because nothing about the championship is wrong.

### The levels

**Critical** — The championship is wrong and stays wrong. Points, standings, results, attendance
records or scheduled work are damaged or destroyed, and either the league is never told or
nothing can put it back inside the season. Also here: a module producing output while switched
off, or failing to produce it while switched on. Also here: the league cannot go on at all — a
step every season needs cannot be completed, by any means inside the bot. Fix before a real
season runs.

**High** — A command or a pipeline does not do its job. The league is blocked, or told something
untrue, but can see that something is wrong, or can put it right by running something again.

**Medium** — The outcome is correct but described wrongly. Or a way to trigger something by hand
is missing, so a pipeline that has stalled cannot be restarted and the loss is terminal for that
round or season. Or the code and the documents disagree, so a decision is owed before either can
be trusted.

**Low** — Nobody loses anything. Cosmetic duplicates, wasted work, a setting that works but
cannot be read back, internal-only detail, dead code, code with no live caller, and gaps in test
naming or coverage.

A missing surface splits between the two. A value you cannot see is an annoyance and is Low; a
pipeline you cannot restart by hand is a dead end and is Medium.

### Calibration

Real cases, and why each landed where it did.

| Issue | Level | Why |
|---|---|---|
| [#113](https://github.com/asergio-marques/f1_league_racing_bot/issues/113) | Critical | Breaks a stated rule, and marks work done that can never be redone |
| [#114](https://github.com/asergio-marques/f1_league_racing_bot/issues/114) | Critical | Charges penalties in a switched-off module, with no way back inside the season |
| [#627](https://github.com/asergio-marques/f1_league_racing_bot/issues/627) | Critical | No season can be approved on the host; nothing the league runs gets past it |
| [#110](https://github.com/asergio-marques/f1_league_racing_bot/issues/110) | High | A configured setting is silently discarded, and the pipeline runs on the wrong one |
| [#112](https://github.com/asergio-marques/f1_league_racing_bot/issues/112) | Medium | Right outcome, wrong self-description |
| [#115](https://github.com/asergio-marques/f1_league_racing_bot/issues/115) | Low | The damage self-cleans; a duplicated notice is all that survives |
| [#118](https://github.com/asergio-marques/f1_league_racing_bot/issues/118) | Low | A setting that is applied correctly but has no command to read it back |

Do not carry a priority across from an older record without re-deriving it. Both of the mistakes
worth learning from went in opposite directions: an entry filed as middling turned out to break a
rule and was Critical, and one filed as serious turned out to clean up after itself and was Low.

## Running the tests

In the virtualenv the README's Setup builds, which holds the pinned requirements and the bot itself
(`pip install -e .`), since the tests import the bot as that installed package:

```
pytest tests/ -q
```

It spreads itself over as many worker processes as the machine has cores and free memory for
(`pytest.ini`); `-n 0` runs it in one. Run it before and after a change and compare. The suite is expected to pass in full; any failure
is a real one, so confirm it on a clean tree before writing it off as pre-existing.

Every change to production code carries its unit tests with it, in the same change.

**Only how the bot functions is tested.** No test checks a document, a tool, CI, the suite itself or
the text of the source code. What the bot is built from counts as how it functions: its commands and
who may run them, the shipped artwork, its fixed lists and the database schema. Rules about the code
belong to the linter, below, which has no tests of its own.

**A test must exercise the code it names.** A helper that recomputes production logic in the test
file is a defect in the test, not a convenience: the copy agrees with itself forever, so it cannot
fail when the shipped code is wrong and it cannot fail when the shipped code is deleted — while
still reporting green and counting towards the coverage figure. Call the function. Where it sits
behind decorators, reach its body with `tests/support/undecorate.py`, which exists for exactly that;
reimplementing is not the fallback. The least visible form of this is a test that branches on
production state and then performs the action itself.

**A test builds its schema from the migrations.** Call `run_migrations` and seed the rows the test
needs; never write a `CREATE TABLE` for a table the migrations already declare. A hand-written copy
has the columns and none of the constraints, defaults or triggers, so a test on it passes on data
the bot refuses. The few exceptions are tests of a database from before the baseline, and of the
backup, which copies a database whole and reads nothing inside it.

No test may require a live Discord bot. Anything needing a running bot or a gateway connection belongs
to the end-to-end specs, below.

Tests that rasterise SVG carry the `rasteriser` marker and need Inkscape, so CI deselects them
with `-m "not rasteriser"`. Run them by hand on a host with Inkscape before reporting image work
complete:

```
pytest tests/ -q -m rasteriser
```

Verify generated images as PNG, never as SVG in a browser — the rasteriser exposes bugs the
browser hides.

CI runs the suite on Linux and Windows and gates on a coverage floor — applied both to `src/` as a
whole and to **each part separately** (each folder under `src/leaguebot/`: the five modules, core,
the framework and `utils`), so a thin part cannot hide inside a healthy average. Read the threshold from
`.github/workflows/unit-test.yml` rather than assuming one. Coverage measures `src/` only;
`.coveragerc` says so and explains why.

Before opening a pull request, check where your change left the module you touched:

```
COVERAGE_CORE=sysmon python3 -m coverage run -m pytest tests/ -q -m "not rasteriser"
python3 -m coverage combine -q
python3 -m coverage json -q -o coverage.json
python3 tools/coverage_by_module.py coverage.json --fail-under 75
```

CI also runs a type check over `src/`, and gates on it. Run it from the repository root the same
way:

```
mypy
```

**Nothing is exempt from it.** There is no `# type: ignore` in `src/`, no module is excused an
error code and no library is skipped, and the linter refuses each. Where the check cannot see something
the code knows, say it in the code — a narrowing with its reason, or one of the helpers that
raises by name — rather than switching the check off.

The rules about how the code is written are checked by the linter, on every pull request. Run it the
same way:

```
python tools/lint
```

It runs [ruff](https://docs.astral.sh/ruff/), the import contracts in `.importlinter`, and the bot's
own checks in `tools/lint/`. A check gives the number of the rule it holds, where it has one: an `ARC` rule is in
[docs/design/architecture.md](docs/design/architecture.md), any other in a specification. Where today's code breaks a rule,
the check lists the breach with the issue that will fix it. Do not add to such a list: keep to the
rule. When you fix a listed breach, delete its line in the same commit. Each database
table is written by one store alone, a file of its owner's `stores/` folder, which the owner's design
file names under "Who writes each table".

**The bot is typed as `LeagueBot`** (`src/leaguebot/framework/utils/league_bot.py`). Declare an
attribute there before the entry point, `src/leaguebot/__main__.py`, attaches it, annotate a `bot`
parameter as it, and reach an interaction's bot through `bot_of(interaction)`. A library that ships
no types is described in `stubs/`; using more of one means extending its stub, which `stubtest` then
holds to the installed version.

**The end-to-end specs** in `tests/e2e/` walk the whole bot through a league's life. A script plays each
without a person, against a fake Discord server on the same machine:

```
python tools/e2e check-host
python tools/e2e 00-base
```

The first says what the machine lacks for a run, which is Linux, Inkscape and the pinned requirements at
most. They are no part of `pytest tests/ -q` or of CI. [tests/e2e/README.md](tests/e2e/README.md) says how they
work, and how to have a run judged. A change to a command, a reply or a post that a spec quotes corrects
the step and its script with it.

## Pull requests

Every pull request tracks at least one issue and carries that issue's labels. A release's notes
are grouped by those labels, and the required check `pr-label-check` refuses a pull request that
breaks any of the rules below.

- **Name the issue in the description.** `Closes #N` closes it on merge; `Part of #N` names an
  issue the pull request fixes only in part, and leaves it open. An issue linked in the sidebar
  counts as well. A pull request tracking no issue is refused, so a change that has none — a
  document, a tool — gets an issue first.
- **Carry a label from each of three groups**, each taken from an issue the pull request tracks:
  - **work type** — `bug`, `feature-request`, `tech-debt`, `documentation` or `question`;
  - **severity** — `Critical`, `High`, `Medium` or `Low`;
  - **module** — `core` or a `module-*` label.

  A pull request tracking several issues may carry any of their labels, but none that no tracked
  issue has. An issue missing a group has to be labelled before its pull request can pass.
- **`internal` follows the files.** A pull request that changes nothing a league sees must carry
  `internal`, which leaves it out of the release notes; one that changes anything a league sees
  must not. A league sees `src/`, `resources/defaults/`, `docs/how-to/` other than
  `test-mode.md`, `README.md`, `requirements.txt` and `pyproject.toml`, the last two being what a
  host installs. A renamed file counts under its old path too.

The check runs again whenever the labels, the description or the commits change. To see what it
will say, run it against the open pull request:

```
python3 tools/check_pr_labels.py <number>
```

Every pull request closed before 2026-09-22 was labelled in one pass (#259). Those tracking an
issue carry its labels; those tracking none were labelled by judgement, their severity estimated
after the fact rather than recorded at the time.

## Releases

A release is cut from `main` when there is something worth delivering, and its number says what
kind of thing that is.

**Versions are `vMAJOR.MINOR.PATCH`**, and a release's tag and its name are the same. Only a tag
of exactly that form names a version.

| Bump | When |
|---|---|
| **minor** | A module lands, or a feature a league would notice |
| **patch** | Fixes that should reach a host between minor releases. A Critical fix is released on its own, without waiting for anything else |
| **major** | Before go-live, go-live itself and nothing else. After it, a release that takes away or changes a command, a setting or a file convention a league relies on, or one a host cannot install without doing something by hand |

**A build between releases is `vMAJOR.MINOR.PATCH-N`**, the last release and the number of changes
merged since it, so `v0.4.0-230` follows `v0.4.0-229`. Pull requests are squash-merged, one commit
each on `main`, which is what keeps the number in merge order. Nobody stamps it: `VERSION` holds two
placeholders, the version and the date and time its last change was made, that GitHub fills in
whenever it packages the code, and a clone asks git instead. **Never write a value into `VERSION`**
— see `src/leaguebot/utils/version.py`.

**Go-live is `v1.0.0`.** Every release before it is marked a pre-release. From `v1.0.0` on the
migration baseline is frozen, and every schema change is a new migration (see `run_migrations`
in `src/leaguebot/framework/db/database.py`).

**To cut one:**

1. In **Actions → Release → Run workflow**, choose `main` and the bump.
2. The workflow refuses unless CI passed on that commit, works out the version from the highest
   tag, and leaves a **draft** release carrying GitHub's notes: every pull request merged since
   the last release, grouped under New features, Fixes and Other changes, with `internal` ones
   left out.
3. Open the draft, write a short summary by module above the generated list, and press
   **Publish**.

**There is no changelog file.** The Releases page is the changelog. A file in the repository
could only be brought up to date through a pull request of its own, which a workflow cannot open
and get checked, so it would fall behind the releases it claims to list.

**A published release cannot be changed.** Releases here are immutable: once one is published,
its tag can be neither moved nor deleted. A draft creates no tag, so put anything right there —
and delete a mistaken draft rather than publishing it.

**An upgrade a host has to act on** is written in the README, under "Upgrading", and names
the version it applies from.

The four releases before this rule were tagged `*_prototype` and named `v0.1-alpha` to
`v0.4-alpha`. On 2026-09-21 they became `v0.1.0` to `v0.4.0`, the last three republished on the
new tags. A clone still holding the old tags drops them with `git fetch --prune --prune-tags`.

### Release candidates

**Every release, patch, minor or major,** is tested before it is cut, by the end-to-end specs in
`tests/e2e/`, in a series of **release candidates**. The `e2e-tester` skill runs them, on a fake Discord
server, and has each run judged. No run on real Discord is owed beside it. That includes a patch: a
fix can break something elsewhere. The one exception is a Critical fix released on its own: it is
tested by the spec of the thing it fixes and by the base spec, `tests/e2e/00-base.md`, and the next
release's candidates cover it in full.

**What goes into a release.** A release's milestone is named for its version, `0.6.0 issues`,
and holds everything built towards it. A module is a label (`module-stewarding`), never a
milestone of its own: an issue has one milestone, so a theme and a release cannot share the
field. A release candidate's milestone is `0.6.0-RC1 issues`, `0.6.0-RC2 issues` and so on, and
holds what the run on that candidate found.

**`main` holds still during a candidate.** From the first tag until the release is cut, only
what a candidate's milestone holds is merged. Work towards the next release waits.

**A candidate is a tagged commit,** `0.6.0-RC1`: no `v`, so that it names no version
(`tools/next_version.py` and the running bot's own version, `src/leaguebot/utils/version.py`,
both read only `vMAJOR.MINOR.PATCH`). Tag a commit CI has passed on, annotated, from `main`. A
candidate is not a release, drafts no notes and runs no workflow, and a tag can still be moved
by hand: do not move one.

**The stages.** When the release's own milestone is done, the first candidate, `0.6.0-RC1`, is
tagged. Every candidate is run against every spec, never only the ones its fixes touched: a fix
is no guarantee against a regression elsewhere. What the run shows is drafted into that
candidate's milestone, `0.6.0-RCn issues`, and when all of it is merged the next candidate,
`0.6.0-RC(n+1)`, is tagged. What a milestone admits narrows with each candidate:

| Candidate | Its milestone admits |
|---|---|
| **RC1** | Every defect, and every feature request that is fit: one a league would notice, or whose fix is small and quick |
| **RC2** | Defects only, of every priority, Low included |
| **RC3 and after** | Critical defects only |

Anything a milestone does not admit is **not** worked into this release. A feature request goes
to the next release's milestone; a defect becomes a **known issue**: it stays open and is
moved to the next release's milestone. The tracker is the record of known issues; there is no
label for them and no list of them in the notes.

**A candidate is accepted when its run shows nothing its milestone would admit,** and the
release is cut from it. A run that shows only what its milestone refuses accepts the candidate
and sends those findings to the next release. RC1 and RC2 admit every defect, so they are
accepted only by a run that shows none (at RC1, nor a feature request that is fit); from RC3 on the series ends at the first candidate whose
run shows no Critical defect.

**The run gives a verdict,** which opens its report:

| Verdict | When |
|---|---|
| **FAIL** | The run shows something the candidate's milestone admits |
| **PASS** | Every spec ran to its end, and nothing of the kind was found |
| **NO VERDICT** | Nothing of the kind was found, but a spec is missing or stopped early, or a step could not be judged |

A fault of a spec or of the tool that runs them is no defect of the bot, and does not fail a candidate
where the record shows that the bot was right. The maintainer can overrule a finding, and has the last word
on the verdict. The outcome is posted as a short comment on the tagged commit, where the next run looks for
what an earlier one found.

**A fault of the tool that leaves a candidate without a verdict** needs no new candidate. It is put right on
a branch from the tag, and the specs are run again from there: while nothing but `tools/e2e/`, `tests/e2e/`
and `.claude/` differs from the tag, the bot tested is still the candidate's. The branch is merged once the
release is cut, so that `main` stays at the tag.

**Cutting the release** is the Release workflow above, on the commit of the accepted candidate.
`main` has held still, so that is its head; check that the accepted tag points at it before
choosing the bump. Nothing is merged between acceptance and the release, not even
documentation.

**A change to an end-to-end spec during a candidate** is a pull request like any other, and the
pull request is its record. It says whether it corrects the spec or relaxes it, so that a run
is never passed by loosening what it checks.
