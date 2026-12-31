---
name: "pick-issues"
description: "Choose which open issues can be worked side by side without their branches colliding: gather the candidates by severity, milestone or the user's own constraints, exclude what is already taken or deferred, work out the files each touches, and return a group whose files are disjoint from each other and from work already in flight, with every exclusion and every risk named. Read-only. Run by fix-issues for its Stage 0, or alone to decide which issues to give to parallel fix-issue sessions."
argument-hint: "Severity labels, a milestone, a count, or constraints in words, e.g. High, or 'milestone 0.5.0-RC1, as many as possible'"
user-invocable: true
disable-model-invocation: false
---

# Choose issues to work in parallel

`$ARGUMENTS` says which issues to choose from: one or more of `Critical`, `High`, `Medium`, `Low`, a
milestone, a number to choose, or constraints in words. If it names none of these, ask what to choose
from. Do not fall back to "the most urgent".

**This skill is read-only.** It creates, assigns, claims and spawns nothing, and it reserves nothing:
run it once for a set of sessions, not once per session. Two sessions given the same issue are stopped
by `fix-issue`'s Phase 1, which refuses an issue already assigned or carrying a linked branch, and by
its re-check just before claiming.

## Gather

```bash
gh issue list --state open --label <Severity> --limit 200 --json number,title,labels,assignees,milestone,body
gh issue list --state open --milestone "<milestone>" --limit 200 --json number,title,labels,assignees,milestone,body
```

Union what the arguments ask for, and say how many candidates there were.

**Every issue type is eligible**, bugs, `tech-debt` and `feature-request` alike (decided 2026-09-17).

## Exclude, with a reason for each

The user sees the rejects as well as the picks.

| Exclude | How to tell |
|---|---|
| Already assigned | `assignees` is non-empty |
| Already has a branch | its number appears in `git branch -r` as `(fix\|feature\|hotfix\|docs)/<N>-` |
| Already has a pull request | `gh pr list --state open --json number,title,headRefName,body` |
| Linked branch not yet pushed | `gh issue develop --list <N>`, on survivors only, to keep the calls bounded |
| Needs the stewarding module | see below |

**Work that needs the unbuilt stewarding module waits.** Stewarding is designed but unbuilt, so an issue
whose fix belongs in it would be planned twice. Recognise it by what the fix needs, not by subject:
penalty and appeal review in the results module is ordinary work, and is never excluded on these grounds.
Say which issues this rule removed, so the user can overrule it.

## Work out the files each touches

Almost every issue here carries a **Where it is** section naming its `src/` paths. Take the `src/`,
`tests/`, `tools/`, `docs/` and `.claude/` paths named there first, then any named inline, and the
functions it names. That is the issue's file set.

**Files already in flight.** Work in progress elsewhere collides just as surely as two picks do:

```bash
git fetch origin
git branch -r | grep -E 'origin/(fix|feature|hotfix|docs)/[0-9]+-'
git diff --name-only origin/main...<each such branch>
git worktree list    # and, for each under .claude/worktrees/: git -C <path> diff --name-only origin/main...HEAD
```

An issue whose file set meets those files is **held back**, naming the branch it waits for. It is not
excluded: it becomes eligible once that branch merges.

## Rank, then pick greedily

Order by severity where several were given, then by how concretely the issue is specified: one naming
its files and its wrong behaviour is ready to work; one describing only a symptom is not. Take issues in
that order, skipping any whose file set meets one already taken, until **three** are chosen, or the
number the user named. "As many as possible" means every issue that stays disjoint.

Disjoint file sets keep the branches from conflicting at merge. **Do not substitute the module label for
this test**: `core` covers around half the tracker, and two `core` issues often touch nothing in common.

## Flag, never silently drop

Each flag goes beside the issue in the result. The judgement is the user's.

- **Too large for one branch**: a feature-request that is a project of its own.
- **Blocked on a decision**: the body says the intended behaviour is undecided. It will come back as a
  question before it comes back as a plan.
- **Likely to stop for questions**: a symptom without a **Where it is**, a rule the body leaves open, or
  a feature-request whose behaviour no specification settles. Every question its build stops on costs
  another run of the workflow, so settle these at Gate 1.
- **Likely over its round budget**: a file set spanning several modules, a sliced issue, or one that
  changes a shared helper many callers use. These are the issues that ran to ten rounds and more.
- **Same cause as another open issue**: the same fault in another module, as #1028 and #1040 are, found
  by comparing the bodies and by searching the open issues for the cause. Name the other issue. Never
  give the two to separate sessions, however disjoint their files: pick one, and hold the other back for
  it, since `fix-issue` looks for the same fault elsewhere and may take it in. Where the other is already
  assigned or on a branch, hold this one back.
- **Image module**: its rasteriser check needs a real copy of `resources/league/` in its worktree, as
  `fix-issue` says.

## Return

1. **The group**: for each issue, its number, title, severity, file set, flags, why it was chosen, and
   the line that starts it in a session of its own: `/fix-issue <N>`.
2. **Held back**: each issue, and what it collides with: a pick, a branch in flight, or a pick or work
   in flight with the same cause.
3. **Excluded**: each issue, with its reason.

When `fix-issues` runs this, it presents the result and waits for approval or amendment. An amendment
that swaps an issue in re-runs the disjointness test against the new group, and says so if it now
overlaps.
