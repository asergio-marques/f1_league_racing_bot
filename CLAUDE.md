# F1 League Racing Bot

A Discord bot for F1 game league racing. Five modules — weather, signup, results & standings,
attendance, and image generation — tied together by seasons, divisions, rounds, teams and
drivers.

## Closing out any change — MANDATORY

**Before reporting any work on this repo complete, invoke the `close-out` skill.**

Three sets of documents carry this project's knowledge and all of them go stale silently:

- `docs/specs/*.md` — **the source of truth for rules.** What the bot shall do, end to end and at a functional level.
- `docs/how-to/*.md` — **what a league is told.** Behaviour, commands and the order to do a job in. One
  guide per module, plus the core bot, each ending with a table of its commands.
- `docs/design/*.md` — **why the code is shaped as it is.** One file per module, plus the
  framework's and `architecture.md`.

Update them by *what changed*, not by the fact that something did. A refactor or a
test-only change needs none of them. A changed rule, a new command, or **a decision the user
made in conversation** needs the specification, and the owning module's how-to guide too when a league
can see it. `README.md` introduces the project and holds no behaviour: it changes only with what the
bot needs, how it is installed or upgraded, its modules, its Discord permissions or where the
documents are.

Decisions made in chat are the ones that go missing. When the user answers a question, that
answer is a project rule from that moment, and the chat log is not where it lives. One about work
that is not being built yet goes into that work's issue, marked "decided" with the date, and into the
specification with the work; where there is no such issue, draft one for the user's yes.

**But only *functional* decisions reach a specification** (decided 2026-08-27). An engineering
decision — a journal mode, a timeout, how connections are handled, where a file lives — is
not functional specification however deliberately it was taken, and **must not** become a new
specification to house it. Its home is the docstring of the module or function it governs, next to
the code it constrains, where it cannot drift; pin the trade-off with a named test where the
decision is one a later reader might otherwise tune away. If a decision seems to have no
documentation home, that is the answer — not a reason to invent a spec. A specification is owed
only where a league would experience the change.

The `close-out` skill holds the detail: house style for each document, where a rule belongs,
and the checks to run — including the `pytest tests/ -q` run. Read it rather than guessing.

## Documentation layout

| Path | Status |
|---|---|
| `docs/specs/` | **Source for rules.** Hand-written. **End-to-end, high-level functional specification only** — what the bot does, as a league experiences it. Every rule carries a permanent number, and some are ahead of the bot on purpose: "Specification rules", below, says what to do where one and the bot disagree, and how rules are numbered. |
| `README.md` | **Source, and an introduction only** (decided 2026-12-26, #1098). What the bot does, what it needs, installing, starting and upgrading it, its Discord permissions, and where to read on. No command reference and no behaviour: a guide holds those. |
| `docs/specs/core_specification.md` | **Source, and the home of everything no module owns** (decided 2026-09-08). Leagues, seasons, divisions, tiers, rounds, sessions, tracks, teams, seats, drivers, the channels and the log, which modules exist, what survives a restart, and test mode. It absorbed `other_changes.md`, `module_list.md` and the signup spec's Driver Profile, Teams, Changes to Seasons and initialisation sections, all four of which are now deleted or trimmed — do not recreate a grab-bag document beside it. A rule belongs here unless a single module owns it: **core owns the driver, signup owns the signing up**, and core names the modules while each module's own spec keeps its enable, disable and dependency rules. |
| `docs/how-to/` | **The source for what a league is told** (decided 2026-08-18, completed by #1098). Task-ordered guides for a league manager. Each ends with a "Commands" table, one row a command with its options and who may run it. **A module's guide covers that module only:** core setup is named as a prerequisite and linked, never explained, and findings about core behaviour belong in the core guide, not in it. The rules for drawing a template are in `resources/defaults/templates/README.md`, and those for artwork in `resources/README.md`. |
| `docs/design/` | **Why the code is shaped as it is** (decided 2026-09-20). `architecture.md` holds what binds every module (decided 2026-09-25, #282), `framework.md` the machinery every part runs on, and one file per module holds the rest, pointing to it rather than repeating it: its structure, the alternatives rejected and the trade-offs taken. **Source for intent, never for detail** — where it and the code disagree about what the code *does*, the code wins and the document is corrected. It restates no functional rule, citing the specification's rule by its number instead. **It documents the design, not its history** (decided 2026-09-25): each decision, and the alternatives it rejected, is written in the section it governs, never gathered in a list at the head; it cites other documentation (the specifications, the constitution, CLAUDE.md, other design files, docstrings) and never an issue or a commit; it keeps no register of where the code falls short, which the linter and the tracker hold; and it records no provenance, neither who took a decision nor when nor how, only the decision and its reasons. A decision constraining one function still belongs in that function's docstring, pinned by a named test: the design file holds the shape, the docstring the local constraint. Written before a module is built and corrected at close-out. |
| `docs/how-to/test-mode.md` | **Derived, hand-written.** For maintainers, not leagues — how test mode *is used*, as a walkthrough. Technical register, not strictly a `how-to/` guide, but placed in the same directory for ease. The **rules** test mode holds to live in the core specification's `## Test mode` section (decided 2026-09-08); this guide stays the walkthrough and its overlap with that section is intended. |
| `tests/e2e/` | **Derived, hand-written.** End-to-end specs in test mode, written as for a person at a Discord server and played by the scripts in `tools/e2e/specs/` against a fake one, which is how a release candidate is tested: the `e2e-tester` skill runs them and has them judged, and no run on real Discord is owed beside it. Each spec names its script and each script its spec, and the two are changed together. `00-base.md` builds an approved season from no database and saves it as a locked backup, and every other spec restores it. Markdown only and **not part of the pytest suite**. Each step quotes its command and the reply or post it expects word for word from `src/`, so a failure is reported by step number. It covers the bot's own behaviour, never a Discord fault. A change to a command, a reply or a post a spec quotes corrects that step, and its script, in the same change (the `close-out` skill's checks). Never read as a rule. Where a run shows that a spec and the bot disagree, change neither, and ask the owner. |
| GitHub issues | **The register of defects** (decided 2026-09-09). Records what is wrong, never what shall be done — do not read an issue as a rule, save for what it marks as decided by the owner, and do not fix one without being asked. Raise one when reading the code turns up a defect out of scope for the task in hand. It replaced a `known_issues.md` kept beside the specifications, whose sixty-six entries were migrated and the document deleted; do not recreate it. `CONTRIBUTING.md` holds the priority levels and what a good issue carries. |
| `docs/constitution.md` | **The principles the bot is held to** (decided 2026-12-28, #987). A few general principles, naming no module and stating no module's rule: the specifications own every functional rule. **It comes first by default:** where another document disagrees with a principle, that document is corrected, save where the principle itself is what is wrong, which is then said and changed openly, never worked around. Each principle has a permanent identifier, such as `[PRI-008]`, and is cited by it. Written in plain, natural language, without the specifications' "shall", and one line a paragraph. Amended by an ordinary pull request, which the project's maintainers approve and which says why. It keeps no version number and no report of its amendments, as git records both. |

## Specification rules

**Where a specification and the bot disagree, neither wins by default.** Look for an open issue
about the rule, by its number and then by its subject, and read what it asks for:

- **that the bot follow the rule:** the rule stands, and the bot is still to be brought to it;
- **that the rule change:** the rule stands as written until that issue is worked, and changes with
  it;
- **that a gap be filled:** no rule covers it yet. What the owner decided in the issue is written
  into the specification with that work.

Where no open issue settles it, ask the owner. Never correct either side on your own.

The `fix-issue` skill gives the two searches, and how to word them so that they find the issue. The
owner is the bot's maintainer, called the user in the rest of this file and in the skills. Nobody else
decides a rule.

**Every rule has a permanent number,** such as `[COR-DIV-007]`, and is cited by it.

- A rule is changed, added or withdrawn on the owner's decision alone, in the same pull request as the
  code that follows it. That holds too where the bot follows the rule today and somebody wants another.
- A section is every rule under one prefix, such as `COR-DIV`, and can run over several headings. A new
  rule takes the number after the highest in its section, wherever in the section it stands.
- A number once merged is never given to another rule. A rule withdrawn leaves a gap; where it held
  the highest number of its section, its line stays and reads "Withdrawn", so that the next rule added
  does not take its number.
- Every plan names the rules it touches by number, and says whether each is followed, changed or
  missing, as the `fix-issue` skill describes.
- Nothing checks the numbers: whoever adds, withdraws or cites a rule makes sure that no number is given
  to two rules, that no rule goes without one, and that every number cited exists and is not withdrawn.

## Working conventions

- **British English** throughout, in prose and in identifiers alike (`colour`, `normalise`).
- **Verify generated images as PNG, never as SVG in a browser.** The rasteriser exposes
  bugs the browser hides — flowed text, substituted fonts, unresolvable image hrefs.
- Inkscape is the SVG rasteriser. It is installed but its PATH entry is unreliable; the
  code probes the conventional install locations, and the `INKSCAPE` environment variable
  overrides.
- `resources/` splits in two. `resources/defaults/` is **tracked** and holds what ships: the
  sixteen default templates, one `fallback.svg` per asset directory, and the closed-set files
  (marker directions, weather icons, `mystery.svg`). No league-specific artwork ships.
  `resources/league/` is where a league puts its own — a folder per class, kept by `.gitkeep`
  and otherwise **gitignored**, so an update to the bot cannot overwrite it and its contents
  never reach a diff. See [resources/README.md](resources/README.md).
- **Stage paths by name. Never `git add -A`, `git add .` or `git commit -a`** (decided
  2026-09-17). Too much here is ignored or untracked for a blanket stage to be safe: the
  league's artwork above, `poc/` below, and the worktrees under `.claude/worktrees/` — each a
  full checkout carrying its own `.git`, which commits as a bare gitlink pointing at a commit
  nobody else can reach. Run `git status --porcelain` and stage from what it shows. The rule
  binds hardest when several agents work in parallel, where a blanket stage cannot tell one
  agent's change from another's; see the `fix-issues` skill.
- **Move or rename a file with `git mv`, in a commit apart from any change to its content**
  (decided 2026-09-25), so git records a rename and the file's history follows it. The move
  into module folders (`docs/design/architecture.md`, "How the code is laid out") and the split of
  `season_cog.py` depend on it.
- **Every pull request tracks an issue and carries its labels; every release is cut by the
  Release workflow** (decided 2026-09-21, #259). The rules — label groups, the `internal` file
  test, the version scheme, when each bump is due — are in `CONTRIBUTING.md`, under "Pull
  requests" and "Releases", and the required check `pr-label-check` refuses a pull request
  that breaks them. Label a pull request as you open it, not afterwards. Go-live is `v1.0.0`.
  `VERSION` holds a placeholder GitHub fills in on download (#258): never write a value into it.
- **Every issue is built through the `work-issue` workflow** (decided 2026-09-26, #461): through
  the `fix-issue` skill, `fix-issues` for a batch, or `design-review` for a design pass. Which issues can
  be worked side by side, in a batch or in parallel `fix-issue` sessions, is chosen by `pick-issues`. It checks
  the plan against `docs/design/architecture.md`, the design files and the specifications before the
  user sees it, writes the failing tests first, then builds, reviews and tests in rounds until
  they pass, and stops for the user at the plan, the tests and the result. Nothing is built by
  hand around it, unless the user chooses the light path at Gate 1 for a mechanical change or one
  that only applies a decided rule, which `fix-issue` describes. How it runs is the skills' to say.
- `poc/` is **gitignored scratch** — the proof of concept, plus the sample assets and the
  earlier template copies. Not a design input, and never something to port code from. The
  one exception is a *rule* it already encodes: `normalize()` in `poc/build_poc.py` calls
  itself "the spec's normalization" and is the authority on the asset slug. Quote the rule,
  never the implementation. Its scripts still resolve `resources/...` paths from before the
  move and will not run until those are repointed.

## Testing

This section holds the rules. The history behind them, where one is kept, sits in the docstrings of
the tests and the settings files that pin them.

- **`pytest tests/ -q` from the repo root, before and after a change, and compare.** It is expected
  to pass in full, and a full run is cheap: a subset is for iterating, never a substitute. Any
  failure is real: never write one off as pre-existing without confirming it on a clean tree. No
  measured duration or test count belongs in this file: measure when you need to know, and keep the
  answer somewhere cheap to correct.
- **Never run two pytest sessions at once.** One session runs its tests in xdist workers, as
  `pytest.ini` asks, sized to the host's free memory (`-n 0` for one process); two sessions race on
  the shared schema template and each other's scratch, and fake a mass failure across unrelated
  modules. Where sessions or agents work in parallel, every run goes behind
  `flock -w 3600 /tmp/f1-pytest.lock`, as the `fix-issue` skill gives it.
- **Only how the bot functions is tested** (decided 2026-12-28, #1158). No test checks a document, a
  tool, CI, the suite itself or the text of the source code. What the bot is built from counts as
  how it functions: its commands and who may run them, the shipped artwork, its fixed lists and the
  database schema. Rules about the code belong to the linter (below), and no test repeats one of its
  checks. The linter itself has no tests.
- **Every change to production code carries its unit tests,** updated or added in the same change,
  and the suite is run. A change reported complete without a run, or leaving tests that no longer
  exercise the new behaviour, is not complete. Every implementation task is covered by a test that
  passes before the next task begins; coverage is never deferred to a polish phase.
- **A test that repeats another is not added.** A test repeats another where an existing test
  already makes its assertion, at the same layer, for the same case: the same outcome checked,
  through the same entry point (a service, a handler, a command, a run through the change queue),
  from the same state and input. A test that runs the same lines but checks another outcome, or
  checks the same outcome for another case or at another layer, is not a repeat. Before adding a
  test, look for one that pins the same outcome, and extend it where it can take the new outcome (a
  further case of a parametrised test, or a further assertion) rather than add another. A repeat is
  dropped, or merged into the test it repeats.
- **No test may require a live Discord bot** — tests stub Discord. The whole bot is tested by the
  end-to-end specs, which `python tools/e2e` plays against a fake Discord server, outside the suite.
- **Scripts in `tools/` are not tested,** those a workflow runs included, and no tests are added for
  them. Bot code a tool uses lives in `src/` and is tested like any other.
- **A test that pins a date pins "now" too**, through the `now` parameter where a service takes one.
- **CI gates on a clean pass, a coverage floor and mypy.** `.github/workflows/unit-test.yml` runs
  the suite on Linux under coverage, gated on failures and errors and on `MIN_COVERAGE_REQUIRED` —
  read the number there, never quote it here — and on Windows, gated on failures and errors only.
  The floor holds for `src/` and for each module: `tools/coverage_by_module.py --fail-under` names
  every module below it, a module being its folder under `src/leaguebot/` (the tool keeps no list of
  its own) and a file outside the package `UNASSIGNED`. A change is not complete if it drops below
  the floor or leaves a test failing or erroring. A new skip needs a reason, and is never a way to
  silence a broken test. To measure by hand (`COVERAGE_CORE=sysmon`, Python 3.12+, is not optional
  on the Pi):

  ```
  COVERAGE_CORE=sysmon python3 -m coverage run -m pytest tests/ -q -m "not rasteriser"
  python3 -m coverage combine -q
  python3 -m coverage json -q -o coverage.json
  python3 tools/coverage_by_module.py coverage.json --module weather
  ```

- **Only `src/` is measured, and `.coveragerc` alone scopes it** — never `pyproject.toml` or
  `setup.cfg`, which coverage ignores while `.coveragerc` exists.
- **Before speeding up the Windows job,** read
  `python3 tools/compare_test_timings.py --run <run id>`, which pairs every test across both jobs'
  JUnit reports (kept 30 days).
- **The rules about the code are the linter's** (decided 2026-12-28, #1157). Run
  `.venv/bin/python tools/lint` from the repository root before reporting any change complete; CI runs
  the same command on every pull request. It runs ruff (`ruff.toml`), the import contracts
  (`.importlinter`) and our own checks (`tools/lint/`), and checks the checkout it lies in. A check that
  the code breaks today lists each breach with the issue that fixes it, and fails on a new breach and on
  a fixed one still listed: fix a breach and delete its line in the same commit. Nothing silences it.
  A new check goes in `tools/lint/`; prove it once by planting a breach, and write no test for it.
  `docs/design/architecture.md` says what each rule is and why.
- **Each table is written by one store,** a file of its owner's `stores/` folder, which the owner's
  design file names under "Who writes each table"; the linter holds the code to it [ARC-DAT-027]. A new
  write to a table is a function of its store.
- **Each of the architecture's rules has a permanent number,** such as `[ARC-DAT-006]`, and is cited
  by it, in the code as in the documents. The numbers are given and withdrawn as "Specification
  rules" has it. Each rule names the test, linter's check or import contract that holds it, or says
  that nothing does; a rule added, or a test or check renamed, keeps that true.
- **mypy checks all of `src/`, not the tests; nothing is exempt, and nothing may be made so.** Run
  `.venv/bin/mypy` from the repository root before reporting a change to `src/` complete. `mypy.ini`
  has no section but `[mypy]`, no library is skipped, and no `# type: ignore` appears in `src/` (the
  linter's `type-check-excuses-nothing` and `type-ignores`). Where the check cannot see what the
  code knows, the code says it: a narrowing with its reason, a helper that raises by name
  (`guild_of`, `channel_id_of`, `sole_row`, `inserted_id`), a declared type; a `cast` only where
  true by construction, with a docstring saying why (`bot_of`, `as_text_channel`). A `None` that can
  really happen is a defect: fix it, with a test, rather than narrowing it away.
- **The bot is `LeagueBot`** (`src/leaguebot/framework/utils/league_bot.py`): every attribute the
  entry point attaches is declared there first, a `bot` parameter is annotated as it, and an
  interaction's bot is reached through `bot_of(interaction)`. A library that ships no types is
  described in `stubs/` (fontTools, APScheduler 3) for the part the bot uses and no more; using more
  means extending the stub, which CI holds to the installed library beside mypy; by hand,
  `MYPYPATH=stubs .venv/bin/python -m mypy.stubtest $(ls stubs) --ignore-missing-stub`. lxml uses
  the pinned `types-lxml`.
- **A test must not depend on what the host carries.** The suite runs on Windows, CI and the Pi,
  which differ in libraries, fonts and libxml2. Never assert on the first item an index yields:
  choose with `sorted()`, never dict or `rglob` order. Where the host's resources are the subject,
  pick one that has the property and `pytest.skip` with a reason where none does. Make the test
  host-agnostic rather than bend CI. Pinning `requirements.txt` governs a virtualenv, not apt's
  `dist-packages`.
- **No test may depend on `.env`.** The entry point reads its settings in `main`, never at import,
  so `leaguebot.__main__` may be imported at module level with no token set; give no test a
  placeholder token.
- **A test that constructs a `discord.ui.View` or `Modal` is `async def`** (`asyncio_mode = auto`
  needs no decorator); never `asyncio.run()` in a sync test.
- **Run with the virtualenv that carries the pins**, built from `requirements.txt` with the bot
  installed into it (`pip install -e .`), never a system Python importing apt's `dist-packages`;
  `pytest.ini` puts nothing on the path. The bot needs discord.py 2.6 or later, which apt does not
  ship. **A worktree sharing that virtualenv runs with `PYTHONPATH=src`** — `tests/conftest.py`
  refuses otherwise — and never runs `pip install -e .`, which moves every checkout onto the
  worktree's code.
- **The suite keeps no scratch:** `pytest.ini`'s retention settings drop a passing test's `tmp_path`
  as it finishes and keep a failing one's until the session ends, and `tests/conftest.py` sweeps the
  template scratch. **A mass failure across unrelated modules is a full `/tmp` until proved
  otherwise:** check `df -h /tmp`, and never read an exit code through `| tail`.
- **The schema is built once:** `tests/conftest.py` substitutes `run_migrations` with one that
  copies a finished template, migrating in earnest only where the target holds data or the
  migrations have changed. Keep calling `run_migrations`; never run the SQL yourself or loop over
  the migrations directory.
- **A test builds its schema from the production migrations, never from a copy:** `run_migrations`
  on a file under `tmp_path`, not `:memory:`, seeded through `get_connection`, parents first. Never
  write a `CREATE TABLE` for a table the migrations declare; a table of the test's own is fine.
  The exceptions are a test whose subject is a database from before the baseline, and one of the
  backup, which copies a database whole and reads nothing inside it.
- **The schema starts from one baseline,** `src/leaguebot/framework/db/migrations/001_baseline.sql`.
  Until go-live (`v1.0.0`) a schema change edits it; from go-live on, every change is a new
  migration numbered after it, with a test of its own, and no applied file is edited.
  `run_migrations` refuses a database recording a migration the bot does not carry; its docstring
  holds the detail.
- **A test that needs Inkscape carries the `rasteriser` marker,** which CI deselects and
  `tests/conftest.py` skips where Inkscape is absent; never a bare `converter_available()` skip.
  Mark only a test that really rasterises (inspects a PNG, asserts pixels or real output paths); one
  that only passes the check monkeypatches `converter_available` to `True` and stays in CI. **Before
  reporting image work complete, run `pytest tests/ -q -m rasteriser`** on a host with Inkscape, and
  verify the output as PNG.
