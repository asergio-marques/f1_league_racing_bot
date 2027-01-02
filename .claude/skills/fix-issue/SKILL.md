---
name: "fix-issue"
description: "Take a GitHub issue from the tracker through analysis and a plan checked against the architecture, the design files and the specs, then claim it — assign the issue and create its fix branch through GitHub so the branch is linked to the issue — and build it through the work-issue workflow: the failing tests first, then build, review and test until they pass, with the user deciding at each gate. Invoke when the user names an issue number to fix."
argument-hint: "The issue number, e.g. 123 or #123"
user-invocable: true
disable-model-invocation: false
---

# Fix a tracked issue

The user has named an issue to fix. Work it in phases, in order: **read it, verify it against
the code, plan the fix, have the plan checked and approved, claim it on GitHub, build it through
the workflow, close out, and open the pull request — labelled — once the user says so.**

The issue number is `$ARGUMENTS`. Strip a leading `#`. If no number was given, ask for one
before doing anything else — do not guess from the tracker.

**One issue per session.** This session re-reads everything it has read at every step, so an
issue started here carries the whole of the last one's stages with it. If this session has already
worked an issue, tell the user and suggest a fresh session before starting; and once this issue's
pull request is open, say that the next one belongs in a fresh session too.

`CLAUDE.md` governs how the work itself is done — testing, British English, the documentation
layout. Follow it; this skill does not restate it. Two of its rules bear directly on this job.

GitHub issues are **the register of defects** — what is wrong, never what shall be done. Do not read
an issue as a rule, save for what it marks as decided by the owner.

**Where a specification and the bot disagree, neither wins by default.** Look for an open issue
about the rule, by its number and then by its subject, and read what it asks for:

- **that the bot follow the rule:** the rule stands, and the bot is still to be brought to it;
- **that the rule change:** the rule stands as written until that issue is worked, and changes with
  it;
- **that a gap be filled:** no rule covers it yet. What the owner decided in the issue is written
  into the specification with that work.

Where no open issue settles it, ask the owner. Never correct either side on your own.

Search both ways, and open what each search finds. Many older issues cite no number, a title may not
say that the issue is about the rule, and a search can return one that is not. GitHub returns only
the issues that hold every word given, so search the subject more than once, in two or three words
each time: the command's name, what it acts on, the fault.

```bash
gh issue list --state open --search '"COR-DIV-007" in:body,comments' --json number,title
gh issue list --state open --search '<two or three words of the subject>' --json number,title
```

The issue being worked counts as one of them. Read `src/` before saying what the bot does. The
product owner in the `work-issue` workflow holds to the same rule.

## Phase 1 — Read the issue

```bash
gh issue view <N> --json title,state,assignees,labels,body,comments
```

(`gh issue view --comments` fails on this repository. Use `--json`.)

Take from it: the behaviour a league sees, the reproduction path, the labels (the module label
names the spec and the how-to guide that own the area), and the priority. Read the comments — a
later one often narrows or contradicts the opening description.

If the issue is already closed, already has a linked branch (`gh issue develop --list <N>`), or
is assigned to somebody, say so and stop for a decision rather than piling on.

## Phase 2 — Verify it against the code

**Do not plan a fix for a defect you have not seen in `src/`.** Issues here are hand-written
from a league's experience and some are months old. Find the function and file the issue names,
read it, and establish for yourself:

- **Does it still reproduce?** The code may have moved on. If it has, report that with the
  evidence that settles it and ask whether to close the issue, rather than inventing a fix.
- **Is the issue's diagnosis right?** The reported line is often a symptom. Trace to the cause.
- **Which spec rules cover it, by number, and does the bot follow each?** Where one and the bot
  disagree, settle it as above. Where that ends with the rule changed or a gap filled, the
  specification's correction is part of the fix, not a separate errand.
- **What tests cover this today, and why did they not catch it?** A defect that passed the
  suite means the suite has a hole; closing that hole is part of the fix.

**Then look for the same fault everywhere else, before planning.** The same fault means the same
cause, whatever a league sees of it: forecasts left up when weather is switched off after the season
ends (#1028) and check-in calls left up when attendance is (#1040) are one fault. An issue that reports
no fault, such as a feature request, has none to look for, and the plan says so.

- **Start from the cause, not the symptom.** Look at what else calls or copies the code at fault, and
  at what does the same job in every other folder under `src/leaguebot/`. Where the fault is in the
  documents, the tools or these instructions, look at the others of their kind.
- **Read each place.** A search hit does not show a fault, and no hit does not rule one out: the same
  job often goes by another name in another module.
- **List every place that could have it,** each as **has it**, **doesn't have it** or **can't have it**,
  with why, and `file:line` for the first two.
- **Search the tracker for the cause,** open issues and closed ones, in several wordings, and open what
  each search finds. Note every open issue with the same cause, every closed one that was the same fault
  somewhere else, and in how many places the fault has been fixed already.
- **Read an open issue with the same cause in full,** comments included, as Phase 1 reads the first. Where
  the plan takes it in, everything it asks for and every decision in it goes into the plan; where it is
  assigned or has a branch, item 9 says so, and the plan does not take it in.

```bash
gh issue list --state all --search '<two or three words of the cause>' --json number,title,state,assignees
```

Raise a **new** issue for any *different* fault you turn up along the way — draft it in the
message and wait for an explicit yes before filing. It cites the number of any spec rule it is about,
as `CONTRIBUTING.md` asks. Do not widen this fix to cover it. The same fault elsewhere goes into the
plan instead, as its item 9, and the user decides there whether this fix covers it.

## Phase 3 — Plan the fix, check it, and have it approved (Gate 1)

Draft the plan. It must carry:

1. **The root cause**, in a sentence, in terms of what a league sees.
2. **The change**, file by file, with the functions touched.
3. **The tests** — every test to be added, modified or deleted, each with the scenario it tests:
   the named tests that fail before the fix and pass after; each existing test the change alters,
   whether its expectation or a call the change rewrites; and each the change makes obsolete. The
   tests stage makes all of them, and the build may change no test after Gate 2, so a test left out
   here stops the build later. Before naming a test to add, look for an existing one that pins the
   same outcome, and plan to extend it where it can take the new one: `CLAUDE.md`'s rule on repeats
   says what counts.
4. **The commit points.** Name each one, and err well on the side of more.
5. **The documents that need updating** — the owning specification and the module's how-to
   guide — or a stated "none, the guides already describe it". A fix that brings the bot
   to a rule it did not follow owes them wherever they describe the old behaviour.
6. **The branch name you propose**, prefixed by what the change is: `fix/`, `hotfix/`,
   `feature/` or `docs/`, matching the convention already on the remote.
7. **The spec rules it touches, by number, and what a league will see.** Mark each rule **followed**,
   **changed** or **missing**, where no rule covers what the plan does, and name the issue that
   settles any disagreement with the bot. A plan that touches no rule says so. The check below
   completes the list; on the light path, where it does not run, the list is yours to get right.
8. **Architecture and design**, from the check below: the rules the fix touches, the listed
   breaches it removes, with their ratchet lines deleted in the same commit, that it adds none, and
   the changes each touched module's design file needs, or that the module has none yet.
9. **Other places**, from Phase 2: the list of every place that could have the same fault, with what
   was found in each; the open issues with the same cause, and the closed ones that were the same fault
   somewhere else. Where nothing else has it, say so. Where somewhere else does, recommend one of
   these, for the user to choose at Gate 1, and draft items 1 to 6 on it:
   - **fix them all together**, in this issue;
   - **fix them through one shared piece**, where the same code would otherwise be written again;
   - **fix this one alone**, saying why the others can wait. What is left goes into one draft for the
     tracker naming every place, not one draft a module, unless an open issue holds it already.

   Where the fault has already been fixed in two places, recommend the shared piece, or say why not.

**Propose the light path where the change is mechanical, or only applies a decided rule.** A
mechanical change qualifies where all of these hold: no rule a league sees is added or changed; no
reply, command or post is new or reworded; and the schema does not change. A traceback kept, a
helper reused, a refactor, and a test-only or tooling change qualify. A change that only applies a
decided rule qualifies too, where every rule a league sees in it is already decided and written in a
specification, and the change applies it site by site, as recording each refusal in the log channel
applies the core specification's rule. A new or reworded rule, a new command, or a
schema change still does not qualify. Say so in the plan, and the user chooses the path at Gate 1.
On the light path:

- no check runs. Item 7 names by number every rule the changed code carries out, each of them
  followed, or says that it touches none; a rule changed or missing takes the plan off the light
  path. Item 8 says "none", the architecture's rules being held by the linter. Item 9 is owed in full:
  the look for the same fault elsewhere is the same on both paths;
- after Gate 1 and the claim, the issue is built by hand in its worktree instead of through Phase
  5: each change with its tests in the same commit, then the full suite behind the lock, as "Running
  beside other sessions" gives it, mypy and the linter (`python tools/lint`);
- one fresh `code-reviewer` agent, through the `Agent` tool, reviews the whole diff against the
  plan, and what it finds is fixed, each in a commit of its own. Tell it that this is the light path,
  and give it items 7 and 9: with no product owner here, it checks the finished work against each rule
  listed, and that every place the plan covers is fixed;
- then Phase 6 and Phase 7, as for any issue.

**A plan may split between the two paths.** Where only some commit points apply a decided rule, the
plan marks them, and the user may choose at Gate 1 to build those by hand, with one independent
review as on the light path, and the rest through the workflow. Name them in `handBuilt` on every
stage: the build treats them as done rather than missing, and its reviewers leave their commits to
that review. Where they depend on nothing the workflow builds, build them first, and record `base`
after them; otherwise build them after Gate 3, before close-out.

Where the user declines the light path at Gate 1, the plan has not been checked: run the check
below, and hold Gate 1 again on the plan it returns. Where the build shows that the change does not
qualify after all, because a league would see something no decided rule covers, or because it needs a
rule changed or one that is missing, stop and tell the user: the issue goes back to the full workflow
from Phase 3. The claim is not repeated, and the commits already made stay, as the hand-built part of
a split plan.

**Otherwise, check the draft through the `work-issue` workflow** (`.claude/workflows/work-issue.js`).
Invoking this skill is the user's opt-in to running it. Its checkers are read-only and cannot
reach the user. **Do not enter plan mode while it runs:** plan mode reaches running agents and
halts them.

```
Workflow({ name: "work-issue", args: { stage: "check", issue: <N>, commit: "<short sha>", modules: [<module>, ...], plan: "<the draft>" } })
```

If the name does not resolve, pass `scriptPath: ".claude/workflows/work-issue.js"` instead.
`modules` names the module of every folder under `src/leaguebot/` the plan touches, and the
module of the issue's label: `core`, `results`, `attendance`, `signup`, `weather`, `image`,
`steward` or `stats`. Three checkers run, the first two side by side and the product owner after
them:

- **the issue reviewer**, against `docs/design/architecture.md` and the linter's ratchet lists, and
  the plan's list of other places against the code;
- **the issue reviewer again**, against each module's design file, where a module has one; where
  none has, no agent runs and the check says so;
- **the product owner**, against the specifications, the constitution and the guides. It
  alone judges a spec rule, and it asks where the documents do not settle something. It also
  settles, in the same pass, the business questions the first two met.

Settle what it returns before the user sees the plan:

- **`failed` is not empty:** resume the run. A missing check is a hole in the plan.
- **A breach the plan would add** changes the plan, as does every item of `planChanges`.
- **A breach the plan can remove** goes into it where the change already touches that code.
  Otherwise it stays with the issue its ratchet line names.
- **A change a design file needs** is a document owed.
- **`questions` go to the user through `AskUserQuestion`, before the plan.** Put the product
  owner's first, as it framed them, with its recommendation first. Two checkers can meet the same
  question and ask it twice: merge those into one before the user sees them. Every answer is a project rule
  from that moment, and a spec correction it calls for is a document owed. Where an answer changes
  the plan's substance, check the plan again, passing the last check's result as `previous`: each
  checker is given the plan as it last checked it and its own earlier result, and judges what the
  amendment changes rather than starting over. A checker whose earlier result was lost checks in
  full. **A plan is re-checked once at most.** Where a second amendment would need a third check,
  the plan is still moving: ask the user instead whether to narrow the scope to the issue as filed,
  and check once more only on their word.
- **`specRulesToSettle`** lists every spec rule the plan would change, or that is missing, unclear, or
  at odds with the code with no open issue to settle it. Each must reach the user as a question: where
  the product owner framed none for one, frame it yourself from the entry. The one exception is a rule
  whose note quotes what the owner already decided in the issue: it goes into item 7 with the quote,
  for the user to see at Gate 1.
- **`citations`**, the rules the product owner cited rather than ask, go into item 7, so that the
  user sees each one and can overrule it.
- **`assumed`** are reversible calls (wording, a log line's form, naming) the checkers took on
  their recommendation rather than ask. List them in the plan under "Assumed", each with what was
  assumed, for the user to overrule at Gate 1; never ask them one by one.
- **`followUps`** are what the plan does not need: a different fault, a neighbouring gap, a
  rule the issue does not name. They never widen the plan. Draft each for the tracker, show the
  drafts beside the plan, and file only what the user approves. **One marked `sameFault`** is a place
  item 9 misses or gets wrong, and no draft: read the code there yourself, correct the list, and see
  whether its recommendation still holds. Where the recommendation now covers another place, or adds
  or drops a shared piece, the plan's substance has changed, and it is checked again as above.

Keep the check's result, saved as "What a stage returns" says: the build is handed items 7 and 8
from it, and a re-check is handed it as `previous`.

**Then present the plan through plan mode: this is Gate 1.** The approval dialog does not always
show the plan, so also send the plan file with `SendUserFile` and paste it. Nothing is created on
GitHub until the plan is approved.

**Where the same fault is somewhere else, the user chooses here what this fix covers.** Approving the
plan takes its recommendation. Where they choose otherwise:

- **Their choice only leaves places out,** and the change in the rest stays as it was checked: remove
  those places from every item of the plan, item 7 included, since the build is handed it as
  `criteria`; draft them for the tracker as item 9 says; and carry on.
- **Their choice adds a place, or adds or drops the shared piece:** redraft the plan and check it again,
  with `modules` naming any added ones, even where it has been re-checked once, since nobody has
  checked that design. Hold Gate 1 again on the result. On the light path the redrafted plan comes
  straight back to Gate 1, or goes to the check where it no longer qualifies.

Once the plan is approved, the scope is fixed: the same fault found later in a place the plan does not
cover is drafted for the tracker, like any other.

## Phase 4 — Claim the issue on GitHub

Only after the plan is approved, and in this order.

**Confirm the active account first**, and that it is the one that should own this work:

```bash
gh api user --jq .login
```

More than one account may be authenticated on a host. If the active one is not the right owner,
stop and say so — do not assign, do not create a branch, do not switch account yourself.

**Assign the active account:**

```bash
gh issue edit <N> --add-assignee @me
```

**Check nobody claimed it meanwhile.** Another session may have taken it since Phase 1:

```bash
gh issue view <N> --json assignees --jq '.assignees[].login'
gh issue develop --list <N>
```

Stop if it is assigned to anybody else or already carries a linked branch.

**Where the plan takes in another open issue,** as its list of other places may, claim that one too:
assign it, and check it as above. It gets no branch of its own: assigned, it is passed over by
`pick-issues`, and the pull request closes it with the first. Where somebody else has it, stop and
ask the user whether to leave its place out.

**Create the branch through GitHub, so it is linked to the issue.** This is the point of the
step: a branch created locally and pushed is *not* linked, and the issue will not show it.
Never substitute `git checkout -b` plus a push, and never pass `--checkout`, which would move the main
checkout onto the branch under whatever else is using it:

```bash
gh issue develop <N> --base main --name <approved-branch-name>
gh issue develop --list <N>        # confirm the link took
```

If the link is missing, do not carry on down an unlinked branch — say so.

**Build in a worktree of the issue's own**, made from the main checkout:

```bash
git fetch origin
git worktree add .claude/worktrees/fix-<N> <approved-branch-name>
cp -r resources/league/. .claude/worktrees/fix-<N>/resources/league/   # image issues: a real copy, never a symlink
```

**Record where the branch starts**, straight after, before anything is committed:
`git -C .claude/worktrees/fix-<N> rev-parse HEAD`. That is the `base` every stage is handed, so its
reviewers read this issue's work and nothing else. After a rebase onto `origin/main` it is
`git -C <worktree> merge-base HEAD origin/main`, never `HEAD`, and never a merge-base taken from the
main checkout.

## Running beside other sessions

Several sessions may run this skill at once, each on its own issue; `pick-issues` says which issues
can go side by side. They share the main checkout, its virtualenv, `/tmp` and the test lock, so every
session keeps these rules, whether or not it knows of another:

- **The main checkout is never moved.** No checkout, pull, reset, rebase or commit in it. Every change
  happens in `.claude/worktrees/fix-<N>`.
- **Every pytest run goes behind the lock**, a handful of tests or the whole suite, the light path's
  runs, the rasteriser check and close-out's included. A second pytest session at once sweeps the first's
  schema templates and scratch, and fails it across unrelated modules:

  ```bash
  cd <worktree> && rm -f LOG LOG.exit && nohup bash -c 'flock -E 75 -w 3600 /tmp/f1-pytest.lock env PYTHONPATH=src <main checkout>/.venv/bin/python -m pytest tests/ -q > LOG 2>&1; echo $? > LOG.exit' > /dev/null 2>&1 & echo $!
  timeout 540 tail --pid=<that pid> -f /dev/null; cat LOG.exit 2>/dev/null || echo still running
  ```

  LOG is a file under `/tmp` whose name starts with the issue number. Repeat the second line until the
  exit code appears; 75 is flock giving up after an hour. The workflow's agents run theirs the same way.
- **The virtualenv is shared and never changed:** `PYTHONPATH=src` makes it test the worktree's code,
  and nobody runs `pip install -e .`.
- **Every file this session writes under `.claude/gates/` starts with the issue number**, workflow
  script copies included: `<N>-<stage>.json`, `<N>-gate-2.md`, `<N>-<stage>-<run>.js`.
- **On the Pi, one session at a time.** Each session's workflow runs agents of its own, and the Pi has
  1.8 GB. Parallel sessions belong on the development host.

## Phase 5 — Build it, through the workflow

The `work-issue` workflow builds the fix, in two stages with a gate between them. Build nothing by
hand. Pass every stage the same arguments:

- `issue`, `modules`, and `plan`: the approved plan, in full;
- `worktree`: the absolute path of `.claude/worktrees/fix-<N>`;
- `python`: the absolute path of the main checkout's `.venv/bin/python`;
- `branch`, and `base`: the commit Phase 4 recorded;
- `criteria`: the plan's item 7, and `checks`: its item 8, which the workflow leaves out of a
  prompt wherever the plan already holds them word for word;
- `handBuilt`: where the plan is split, the commit points built by hand, by the names the plan
  gives them;
- `decisions`: every answer the user has given on this issue, word for word, with its date. A
  spec change an answer calls for is written by the build, as a document owed;
- `citations`: for the build, the tests stage's `citations`, so that rules cited there carry on;
- `provisional`: for the build, the tests stage's `provisional`, less any the user overruled, so that
  the calls taken there bind the build too;
- `testsHead`: for the build, the commit at which the user last approved the tests at a Gate 2:
  the last of the tests stage's `commits` then, in this pass or, where a pass after a rejection at
  Gate 3 skipped the stage, an earlier one. It is `base` only where no tests stage has run on the
  branch at all. After a rebase it is that commit as the branch now carries it. From it the build
  changes no test but those the next paragraph allows. Pass it to a tests stage run again once the
  build has begun too, with the build's last `adjusted` and `pinned`: it then accepts as passing each
  test whose marker the build has removed, in some of its cases or all, and each the build adjusted or
  added that passes; and it leaves to the build each failure that was there before its own commits;
- `models` and `efforts`, each `{role: value}`, only to override a role's default. Every stage,
  the check included, takes them. The roles are `testsBuilder` (the tests stage's builder),
  `builder` (the build's), `issue`, `code`, `product`, `design`, `tester` and `triage`. By default
  Sonnet runs the build's builder, and the tester at low effort, and Opus runs every other role, all
  at high effort but the tester. A model is `opus`, `sonnet` or `haiku`, and `fable` is refused; an
  effort is `low`, `medium` or `high`, and none above high is taken.

**Leave the worktree alone while a stage runs:** its builder is working in it.

### The tests stage, then Gate 2

```
Workflow({ name: "work-issue", args: { stage: "tests", ... } })
```

The builder makes every change to `tests/` the work needs, and no production code: it adds the
tests the plan says fail before the fix, changes the existing tests the fix alters, deletes those
it makes obsolete, and changes the fixtures and helpers they need. It adds no test that repeats
another, by `CLAUDE.md`'s rule: it looks for an existing test first and extends that where it can,
and the issue reviewer flags a repeat as material, to be dropped or merged before Gate 2. Each
test that fails before the fix is marked `xfail(strict=True)`, so that every commit stays green;
one that passes already, as after a rejection at Gate 3, is left unmarked, and the tester checks
that it passes. The linter's ratchet lines are in `tools/lint/`, not among the tests, and are the
build's, which deletes each with its breach.

The builder lists every test it adds, modifies, deletes or moves, each with the scenario it sets
up, what it expects, what it did before where it is modified, and why it goes where it is deleted;
and every fixture, helper or value it changes, with what it now does. It returns only what it
changes in the list, which the workflow keeps and merges. The tester runs
`tools/changed_tests.py` against the branch, and the round is not green until the list matches it
entry for entry. The tester shows each test's real failure, and the product owner and the issue
reviewer judge whether each fails for the right reason, whether each entry says what its test
does, and whether together they pin every spec rule the fix touches and everything a league should
see. Skip the stage only where the approved plan changes no test at all, and said so.

When it returns `passed`, **Gate 2**, which is shown in a file of its own:

1. Write the result's `report`, word for word, to `.claude/gates/<N>-gate-2.md` in the main
   checkout, replacing any earlier one. It lists every entry, labelled A1, M1, D1, MV1 and S1 on,
   with its scenario, then the product owner's summary and every rule cited. Where the summary is
   empty, get it as "What a stage returns" says and put it in place of the line that says so.
2. Send the file to the user with `SendUserFile`.
3. Ask through `AskUserQuestion`, naming the file and giving the result's `counts` ("15 added,
   1 modified, 1 deleted, 0 moved; 6 supporting"). The options are to approve the tests or to
   change them. A change goes into `decisions`, in the user's words, with the node id written
   beside each label they name, and the stage runs again with this result as
   `previous`. The file it writes next marks each entry new or changed since, and lists any gone.

### The build stage

```
Workflow({ name: "work-issue", args: { stage: "build", ... } })
```

Each round, the builder builds or fixes, and commits. Then four checkers look at the branch side
by side: the issue reviewer against the architecture, the design, the issue and the plan; the
code reviewer for defects in the code; the product owner against the spec rules and the
acceptance criteria; and the tester, who runs the whole suite behind the test lock, mypy and the linter. A
design verifier follows the issue reviewer wherever the branch changes a design file. The rounds
repeat until nothing material is open, no question is, and the suite, mypy and the linter are green, within
the stage's round budget (see `capped` below). A builder carries out at most three commit points, or three findings, in
one piece, and hands the rest to a fresh builder, which carries on in the same round; the round is
reviewed once, after its last piece. A question a piece asks goes at once to the checker whose
ground it is: where every one is answered from a written rule or taken on its recommendation, the
next piece carries on with the answers, which the next gate lists among the calls taken; one that
needs the user ends the pieces. A proposed test change does not end them: the round's proposals
reach the user together. Tell the user it takes about ten agents for a fix that passes on its second
round, one more for each piece a builder hands off, and one or two for each piece whose questions
are settled mid-round, one for each kind of question it asks;
the design verifier and, in a tests round that cannot pass, the issue reviewer are left out of a
round they have nothing to do in.

**The build changes no test the user did not approve at Gate 2,** but three kinds. From `testsHead`
it may remove the issue's markers, rewrite the imports and patched paths that a move of the plan's
rewrites, and adjust a stub, fake, fixture or exact-call assertion that the plan's own change
breaks, to the new shape and no further. It lists each adjustment in `adjusted`, the code reviewer
judges each, and Gate 3 shows each to the user (decided 2026-09-30, #483). And it may add a new test
function, never change, delete or move one, nor a fixture or helper, that pins a fix it made for an
open material finding, listed in `pinned` by that finding's id: the code reviewer judges each, and
Gate 3 shows each (decided 2026-12-16, #892). Nothing else under `tests/`. The tester runs
`tools/changed_tests.py` from `testsHead` each round, and any other change goes back to the builder
to revert. A test change the build needs, including one a checker's finding calls for, is proposed
in `testChanges`, and the stage stops for the user.

### What a stage returns

**Save every result to a file, and read into the conversation only what the next step needs.** A
result runs to tens of kilobytes, and whatever this session reads it re-reads at every later step,
to the end of the issue. When a stage returns, copy its whole result from the task's output file to
`.claude/gates/<N>-<stage>.json` in the main checkout (gitignored), a new name for each run, and
print from it only what is acted on: `status` and `failure`; `escalations`, `testChanges` and
`provisional`; the ids and titles of `openMaterial` and `minor`, with the `why` and `fix` of those put to the user;
`counts`; `adjusted`; and `report` or `summary`, written straight to the gate's file. A result is too large to
pass back inline, so where a run needs one as `previous`, or a tests stage's `citations`, copy the
workflow script into `.claude/gates/` as `<N>-<stage>-<run>.js`, write the saved JSON in place of `ARGS.previous` or
`ARGS.citations`, and run the copy by `scriptPath`: the Workflow tool runs a script only from the
working directory. The Workflow tool takes a script of 512 KiB at most, so bake in only the fields
the workflow reads from `previous`: `stage`, `status`, `lastRound`, `roundBudget`, `decisionsDigest`,
`ledger`, `citations`, `provisional`, `commits`, `separateDefects`, `lastFailures`, `lastRed`,
`stallStreak`, `reviewedAt`, `designFiles`, `testsHead`, `testChanges`, `adjusted`, `pinned`, `tests` and
`support`, and for the tests stage `shown`, `listSeen` and `stageBegan` as well. Leave out the rest, `report` and
`lastTest` above all. Keep `listSeen` and `shown`: without them the next run sends its reviewers the whole list again
and the next Gate 2 loses its marks.

- **`question`:** put `escalations` to the user through `AskUserQuestion`, the business ones as
  the product owner framed them, its recommendation first. Merge any two that ask the same thing.
  One marked `unframed` comes as its asker wrote it, since no checker settled it: frame it for the
  user in plain terms first. Add the answers to `decisions`, and run the same stage again with
  this result as `previous`, so its rounds carry on. An escalation that carries `finding` is a
  dispute the user rules on: pass their choice as `rulings: { "<finding>": "fix" }` or `"leave"`.
  Every such dispute needs a ruling, or the stage refuses to run; a finding left as built is
  closed. `rulings` carries the last result's findings only, never an older run's. Where `failure` names the host as well, repair it before the stage runs again.
- **`testChanges`**, on a `question` result from the build, are the test changes it needs and has
  not made. Put each to the user through `AskUserQuestion`, in the question itself: the test, the
  change, its scenario, what it expects, and why the build needs it. The options are to make it, to
  change it, or to refuse it and build without it. Record each answer in `decisions`, answer any
  `escalations` beside them, and then:
  - where one is to be made, run the **tests stage** again with its own last result as `previous`,
    to make it; hold Gate 2 again on the file it writes, where the new entries are marked; and then
    run the build again with its last result as `previous` and the new `testsHead`;
  - where every one is refused, run the build again with its last result as `previous`, and pass
    as `"leave"` in `rulings` each open finding whose only remedy was a refused test change: it has
    nowhere else to go, and would otherwise hold a green build to its round budget.
- **`provisional`** are the reversible calls the stage took on a checker's recommendation rather
  than stop for: wording, a log line's form, naming. They bind the builder until overruled. Show
  `provisionalNew`, the calls no gate has shown yet, at the next gate, where the Gate 2 report
  already lists them by id, and let the user overrule any in the same answer. An overruled call's
  answer goes into `decisions`, and its id into `overruled` on the stage's next run, which drops
  it; the run always gets a round to apply it. Never ask them one by one.
- **`capped`:** the stage has spent its round budget (`tests` 3, `build` 4, counted across all its
  runs) without passing. **`stalled`:** it stopped early because it was not converging, two rounds
  running opening as many material findings as they closed, or failing the same way twice; `failure`
  says which. Either goes to the user as one question, with what is still open, and three choices:
  finish on the light path by hand (recommended), allow one more round, or accept the branch as it
  stands and draft what is open as follow-ups. One more round is a run with `previous` and, for a
  capped stage, `roundBudget` one above its `lastRound`, which later runs keep; for a stalled one,
  `maxRounds: 1`. Never raise the budget without the user's word. A run the user starts in any
  other way, after answering its questions, asking for changes at its gate, or deciding anything
  since the last run, capped or stalled included, always gets a round: the workflow knows it by
  `decisions`, so write every such answer there before the run.
- **`unfinished`:** run it again once, with `previous`. A second `unfinished` goes to the user,
  with `openMaterial` and `lastFailures`. A finding there that the user once wanted made, though
  it was found minor, can still be left: pass it as `"leave"` in `rulings`.
- **`failed`:** read `failure`. A host at fault, such as a full `/tmp`, is repaired and the stage
  run again. A builder that returned nothing, or a checkout on the wrong branch, is looked into
  before anything runs again.
- **`separateDefects`** are drafts for the tracker. Draft each in full, wait for an explicit
  yes, and file only what is approved.
- **`minor`** findings are left by default. List them once, in the next gate's question, and let
  the user name any they want made: those go back to the same stage, with this result as
  `previous` and each as `rulings: { "<id>": "fix" }`, which makes it owed and has its checker
  confirm it. Pass every other as `"leave"` in that run, so that none is listed twice. Nothing is
  fixed by hand, however small.
- **`leftForBuild`**, on a tests stage run during a build, are the failures that were there before its
  own commits. They hold up nothing and need no answer: the build's own tester finds them again. Name
  their number at Gate 2.
- **An empty `summary`** on a `passed` result means the product owner left it out twice. Ask a
  `product-owner` agent for it through the `Agent` tool, with the branch and the criteria, before
  the gate. At Gate 2, give it the result's `tests` with their labels, and have it cite them.

A checker that returned nothing is never read as a pass: the stage cannot pass without it.

**For the image module, look at the pictures yourself.** The build's suite includes the
`rasteriser` tests wherever Inkscape is installed, but no agent looks at what they draw. Run
`pytest tests/ -q -m rasteriser` in the issue's worktree, on its copy of the league's artwork and
behind the lock, and check the output as PNG, never as SVG in a browser. CI deselects the marker, so nothing else catches a break.

### Gate 3 — acceptance

When the build returns `passed`, put the result to the user through `AskUserQuestion`. Show the
product owner's acceptance `summary`: what a league will now see, criterion by criterion, with the
test that proves each, and every rule it cited. List beside it, once, every `provisional` call,
every `minor` finding, every test in `adjusted`, with why the build changed it after Gate 2, and
every test in `pinned`, with the finding whose fix it pins,
for the user to overrule or name in the same answer. The options are to
accept it or to reject it.

**On a rejection, ask what should change in terms of behaviour**, and take the answer in the
user's own words. It is a decided rule. Add it to `decisions`, amend the plan with it, and go
back to Phase 3's check, passing `worktree` and `base` as well, so that the amendment is checked
against the branch as built, and the last check's result as `previous`, so that each checker judges
what the amendment changes. Then come Gate 1, the tests stage, Gate 2, the build and Gate 3
again. The claim is not repeated, and the commits already made stay.

On acceptance, go on to Phase 6.

## Phase 6 — Close out

Invoke the `close-out` skill before reporting the work complete. It is mandatory, and it covers
the specifications, the how-to guides and the test-suite run.

A bug fix that restores what the guides describe needs no document change — but that
is an outcome `close-out` reaches, not a reason to skip it. Any **decision the user made in
conversation** while planning this fix is a project rule from that moment and belongs in the
specification, whatever the issue said. That includes every answer the user gave to a business
question at a gate or mid-build, and every behaviour change they asked for at Gate 3: each goes into
the specification, and into the module's guide where a league sees it. The build has written
these as documents owed, and its product owner has checked them; close-out confirms none was
missed. A rule the product owner cited needs nothing, being written down already. Where the user
ruled that the code was right and a spec wrong, the spec's correction is owed the same way.

Reference the issue by number in the closing report, and say plainly whether it is fixed,
partly fixed, or turned out not to reproduce.

## Phase 7 — Open the pull request

**Only on the user's explicit yes.** Push the branch and open the pull request against `main`,
and **label it as you open it** — a pull request here is refused by the required check
`pr-label-check` until its labels come from the issues it tracks. The rule is in
`CONTRIBUTING.md`, under "Pull requests"; in short:

- **Name the issue in the body.** `Closes #<N>` for a full fix, `Part of #<N>` for a partial one.
  Every other issue the plan took in gets a line of its own, by the same test.
- **Copy one label from each group on the issue** — its work type, its severity and its module. Where
  the plan took in others, add their module labels, and take the highest severity among them.
- **Add `internal`** when the change touches nothing a league sees, and never otherwise. The
  file test is in `CONTRIBUTING.md`, and the check applies it.

```bash
gh pr create --base main --label <work-type> --label <severity> --label <module> [--label internal] ...
python3 tools/check_pr_labels.py <PR>
```

The second command runs the check by hand, so a missing label is found before the workflow
reports it. Correct one with `gh pr edit <PR> --add-label` or `--remove-label`.
