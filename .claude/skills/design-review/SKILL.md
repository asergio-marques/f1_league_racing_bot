---
name: "design-review"
description: "Work one module design pass — #283 core, #284 results, #285 attendance, #286 signup, #287 weather or #288 image: inventory the module and review it against docs/design/architecture.md and current Python practice through the review-module-design workflow, correct what diverges commit by commit, and land the module's design file with the last correction. Invoke when the user names one of those issues or modules for a design review."
argument-hint: "A module — core, results, attendance, signup, weather, image — or its issue number, 283–288"
user-invocable: true
disable-model-invocation: false
---

# A module design pass (#283–#288)

Each of these issues asks for the same three things: **review the module's shape against the
architecture, correct what diverges, then write it down** (decided 2026-09-20). The design
file merges in the same pull request as the last of the corrections, so that the document and
the code cannot disagree at the moment they land.

| Module | Issue | Design file | Rules it cites, never restates |
|---|---|---|---|
| core | #283 | `docs/design/core.md` | `docs/specs/core_specification.md` |
| results | #284 | `docs/design/results_module.md` | `docs/specs/results_module_specification.md` |
| attendance | #285 | `docs/design/attendance_module.md` | `docs/specs/attendance_module_specification.md` |
| signup | #286 | `docs/design/signup_module.md` | `docs/specs/signup_module_specification.md` |
| weather | #287 | `docs/design/weather_module.md` | `docs/specs/weather_module_specification.md` |
| image | #288 | `docs/design/image_module.md` | `docs/specs/image_module_specification.md` |

The file names were settled in #282 and are not revisited. **#289 is not this skill's job.**
It reconciles a document with no code behind it, and it comes last.

`$ARGUMENTS` names the module or the issue; strip a leading `#`. If neither is given, ask —
do not pick one. `CLAUDE.md` governs the work itself, and [`fix-issue`](../fix-issue/SKILL.md)
Phases 4 and 7 govern claiming the issue and opening the pull request. Neither is restated
here.

## What is automated, and what is not

The inventory, the review and the verification run through the **`review-module-design`
workflow** (`.claude/workflows/review-module-design.js`). Invoking this skill is the user's
opt-in to running it. Its agents are read-only and cannot reach the user.

The corrections are built through the **`work-issue` workflow**'s build loop
(`.claude/workflows/work-issue.js`), one commit at a time on one branch, in the main checkout
(Phase 7). They are never fanned out to parallel builders: they touch the same files, and the test
suite runs one session at a time.

Every decision, the plan, every issue filed and every push goes through the user. **Do not
enter plan mode while the workflow runs.**

The yardstick is `docs/design/architecture.md`, then `docs/design/framework.md` for the machinery
every module runs on, `docs/design/core.md` for every module but core, and then
[`python-practices.md`](../architecture-review/python-practices.md) for what those leave open. Once
the architecture has decided something, its decision wins over the practice file. The architecture
describes the shape the code is to have, so the pass's work is to bring the module to it, section by
section, and its design file describes the module in the architecture's terms: its changes as the
queue carries them, its posts by kind, its timed events and start-up work, its hooks and its command
group.

## Phase 0 — Resolve, and check the gates

```bash
git fetch origin
git show origin/main:docs/design/architecture.md >/dev/null && gh issue view 282 --json state
git show origin/main:docs/design/core.md >/dev/null && gh issue view 283 --json state   # not for core
gh issue view <N> --json title,state,assignees,labels,body,comments
gh issue develop --list <N>
```

- **Blocked by #282** until `architecture.md` is on `origin/main` and #282 is closed. Every
  pass except core is also **blocked by #283** until `core.md` is on `origin/main` and #283
  is closed. If blocked, stop and say which gate failed. Without them, the pass would invent
  its own idea of the architecture, which is what the ordering exists to prevent.
- **Order.** #283 names the order results, attendance, signup, weather, image. If an earlier
  pass is still open, say so and ask whether to go ahead out of order. The issues block only
  on #283, so it is the user's call.
- Stop if the issue is closed, assigned to someone else, or already has a linked branch — as
  `fix-issue` Phase 1 does.

## Phase 1 — Read

- **The issue, with its comments** (`--json`; plain `--comments` fails here). Its "What the
  document should settle" names the topics this file must cover beyond what every module file
  covers (Phase 5).
- **`architecture.md` in full.** Note this module's entries in the linter's ratchet
  lists, and the open issues for this module. Those are this pass's to remove.
- **The Architecture & design milestone** (`gh issue list --milestone "Architecture & design"`).
  Its bot-wide issues (the package and module folders, the change queue, the start-up sweep,
  the post handlers, full errors in catch-alls, module command groups) each carry a correction
  across every module. A divergence one of them carries is that issue's: the pass names it,
  says what this module adds to it, and files nothing new for it. Where the issue has already
  landed, the module's part of it is this pass's to finish.
- **`framework.md`**, for every module, core included: the machinery's design.
- **`core.md`**, for every module but core.
- **The module's specification.** A design file cites its rules, by number, and never restates them.
- **The issues the pass names as its cases** — #189 for results; #238 for attendance; #127,
  #248 and #427 for signup; #425 for weather; #164 for image; #155 for core. They show the
  classes of defect this pass is meant to catch.
- **`docs/design/steward_module.md`**, for the register.

## Phase 2 — Measure

```bash
sha=$(git rev-parse --short HEAD)
python3 tools/architecture_survey.py --module <module> > /tmp/design-survey-<module>-$sha.md
```

Set the figures the issue quotes beside today's and report any drift. Keep the file: Phase 11
compares against it.

## Phase 3 — Review, through the workflow

Tell the user it fans out about ten agents, and up to sixteen if the completeness check finds
gaps.

```
Workflow({ name: "review-module-design", args: { module: "<module>", commit: "<sha>", survey: "<the survey's full text>" } })
```

If the name does not resolve, pass `scriptPath: ".claude/workflows/review-module-design.js"`
instead.

The workflow inventories the module in three aspect groups and reviews three concerns against
the whole inventory. It sends each concern's findings to a verifier that tries to refute them,
and has a critic check that everything the design file owes is supported. When it returns:

- **`failedConcerns` or `missingAspects` is not empty:** resume with `resumeFromRunId`. The
  design file is written from the inventory, so a missing aspect is a missing section.
- **Refuted findings** are dropped, with a count and two or three examples for the user.
  **Uncertain** ones are settled by you, from the code, before they go further.
- **Spot-check at least one confirmed finding per concern** yourself.
- **`forArchitecture`** findings are proposals to amend `architecture.md`, `framework.md` or
  `core.md`, and
  go to the user as decisions.
- **`suspectedDefects`** are things a league would see. They go into the Phase 9 batch as
  drafted bugs. A design pass changes no rule a league experiences.
- **Prose that disagrees with the code**, from the inventory, is a correction owed. Usually
  the docstring is wrong (#127 found exactly that). Where the prose is a specification's, neither it
  nor the code is corrected here: some rules are ahead of the bot on purpose. Settle it as
  `CLAUDE.md`, "Specification rules", says. Where that takes the user's answer, the answer goes into
  an issue of the Phase 9 batch, since a pass changes no rule.

## Phase 4 — Questions

Only genuine decisions go to the user, through `AskUserQuestion`. These include: an
amendment to the architecture; a correction whose size is borderline, where the choice is to
make it here or defer it to a new tech-debt issue; and a finding whose options trade off
real things. Lead with what the bot does and what goes wrong because of it. Put the
recommended option first, and give each option's cost and failure mode. An answer is recorded
in the design file, which is where the "why" lives, and is never recorded in a specification. If the
pass stops before that file is committed, offer to record the answers as a comment on the
issue, each marked "Decided <date>", and post it only on an explicit yes.

## Phase 5 — Plan, and have it approved

Present the plan in plan mode. Also send the plan file with `SendUserFile` and paste it. The
plan carries:

1. **The corrections, file by file.** For each: the functions touched, and the test that pins
   it. That is a named test that fails before and passes after, or, for a pure move, the
   existing tests that must stay green and the ratchet entry it removes.
2. **The order.** Pure moves and renames go first, each green on its own, with behaviour
   preserved throughout.
3. **What is deferred** to new tech-debt issues, and why each is too large for this pass.
4. **Amendments to `architecture.md`, `framework.md` or `core.md`**, where the user took any.
5. **The outline of the design file.** List the contents every module file covers, each
   against the section of `architecture.md` it answers to:
   - its tables, what each row means and who writes each, its own columns on core's tables, and any link of its
     own that stops a delete ("The database");
   - its services and what each owns ("How the code is laid out");
   - its changes as the change queue carries them: what starts each, its steps, and which must
     be all or nothing ("How a change is carried out");
   - its timed events, what each declares when missed, and the start-up work it owes ("Timed
     work and restarts");
   - what it posts, of which kind, where, and how it finds a message again ("Posting to
     Discord");
   - how it meets core and the other modules: the hooks it signs up to or declares, its entry
     in the dependency table, and its command group ("How modules and core fit together");
   - how it fails ("Errors and failures");
   - the constraints a later reader might tune away.

   Add the issue's own topics, and map each to the inventory facts behind it. There is no
   divergence section (CLAUDE.md, the `docs/design/` row).
6. **The commit points.** Err well on the side of more. The design file comes last, in the
   same pull request as the final correction.
7. **The documents owed.** These are the design file and any docstrings the inventory found
   wrong. A file's module is the folder it sits in, so nothing records it apart; a file
   outside `src/leaguebot/` is gated as `UNASSIGNED` and fails CI.
8. **The spec rules the corrected code carries out**, by number. Each is followed: a pass changes none
   and adds none.
9. **The branch name**, following `fix-issue`'s convention.

## Phase 6 — Claim the issue

Follow `fix-issue` Phase 4 exactly.

## Phase 7 — Correct, through the build loop

The corrections are built by the `work-issue` workflow, as [`fix-issue`](../fix-issue/SKILL.md)
Phase 5 builds a fix, with `kind: "design-pass"` and three differences:

- **No check stage.** This pass's own review is that check, and the plan approved in Phase 5
  already carries its results. Pass the plan's corrections and ratchet entries as `checks`, the
  user's answers from Phase 4 as `decisions`, and no `criteria`: nothing a league sees may change.
- **The tests stage runs only where the plan names a test that fails before a correction.** A pure
  move or rename is pinned by the existing tests staying green, and by the ratchet entry it removes.
  Where it runs, Gate 2 follows it as in `fix-issue`, and the build is passed `testsHead`, so that
  it changes no test the user did not approve there. Where it does not run, no `testsHead` is
  passed, and the build updates the tests its moves need, as a pure move always has.
- **No Gate 3.** A design pass changes nothing a league sees. The product owner confirms exactly
  that in every round, and anything a league would notice is a finding. The pass keeps its own
  second review, in Phase 10.

`modules` is this pass's module, and any other whose folder a correction touches. The `worktree`
is the main checkout, on the pass's branch; leave it alone while a stage runs. The `base` is
`git rev-parse HEAD` taken straight after Phase 6's claim. What the stage returns is handled as
`fix-issue` Phase 5 says, with the minor findings settled before Phase 8 rather than Gate 3. The builder keeps to what this phase has always
asked, and the checkers hold it to that:

- **One correction per commit**, with its tests, staged by name from `git status --porcelain`.
  `git mv` for moves, in commits of their own, so history follows the file.
- **Tests behind the lock**, and `.venv/bin/mypy` and `.venv/bin/python tools/lint` before each
  commit that touches `src/`.
- **This module's entries leave the ratchet lists as they are corrected.** The linter
  fails on an entry whose breach has gone, which is how it tells the builder.

Two checks stay yours, once the build has passed:

- **Coverage.** A file moved into another module's folder moves its coverage with it: run
  `python3 tools/coverage_by_module.py` on a fresh report and check that module still clears the
  floor.
- **For the image module:** run `pytest tests/ -q -m rasteriser` by hand, in the main checkout
  (a worktree has no league artwork), on a host with Inkscape. Verify the output as PNG,
  never as SVG in a browser. CI deselects the marker, so nothing else catches a break.

## Phase 8 — Write the design file

Write it once the corrections are in, from the inventory, and re-check each claim at the
branch's final commit, not at the survey's.

- **Title and opening.** The title is "# <Module> — why the code is shaped as it is". The
  opening says what the file holds, that it cites rules instead of restating them, and that it
  is corrected at close-out.
- **Cover the contents Phase 5 lists and the issue's own topics**, or say why one is absent.
- **Cite `architecture.md` by the number of its rule, and `framework.md`, and `core.md` for modules,
  by section; never restate any of them.** For core, describe its implementation of the
  cross-cutting mechanisms as core's own code, and leave the rules those mechanisms serve to
  `architecture.md`.
- **Record a rejected alternative only where something preserves it**: a docstring, an issue,
  a commit or a test. Check it against that record, but cite only documentation (a docstring
  by name, a spec section, another design file), never an issue number or a commit. Where the
  record is gone, describe the shape as it was built and leave the rationale out. Never
  reconstruct an argument nobody made. The choices the user made in Phase 4 are recorded here,
  and this file is their record.
- **Write each decision where it applies.** A decision and its "*Rejected:*" lines go in the
  section they govern, never in a list of decisions at the head, and with no provenance: not
  who took it, when or how, only the decision and its reasons.
- **A constraint on a single function** stays in that function's docstring, pinned by a named
  test. The file holds the shape.
- **No register of shortfalls, and no issue numbers.** What still diverges after the pass is
  held by the ratchet lists and the tracker, not the file.
- **Register it with the `work-issue` workflow** in the same commit: add the module and its file to
  `DESIGN_FILES` in `.claude/workflows/work-issue.js`. Until it is there, the check stage runs no
  design agent for the module's plans, and holds them to `architecture.md` alone.

## Phase 9 — The divergence batch

Bring the divergences back as one reviewed batch at the end of the pass, as the issue says.
Verify each against `src/` again. Draft every issue in full in one message — its title, its
labels (work type, severity and module) and its body — together with the suspected defects as
`bug` drafts and the diffs to any existing issue. Wait for an explicit yes, and file only what
is approved. Then write the numbers into the design file and into any ratchet entries, and
commit.

## Phase 10 — Second review

Review the file yourself first, against the seven checks in `.claude/agents/design-verifier.md`.
Then give it to a **fresh** `design-verifier` agent (job 2), in the foreground. Fix what it
confirms, and run it again if the fixes were more than wording. Tell the user what it found.

## Phase 11 — Measure again, and close out

Run the survey for the module again, and report before and after for every figure the issue
quoted and every ratchet entry removed. Fetch; if `origin/main` has moved, rebase before
measuring coverage. Then invoke the `close-out` skill. Production code changed, so it owes a
coverage comparison before and after.

## Phase 12 — The pull request

Only on the user's explicit yes, by `fix-issue` Phase 7: `Closes #<N>`, the labels copied from
the issue, and `internal` decided by `CONTRIBUTING.md`'s file test. Include the survey's
before-and-after figures as one line of the body.
