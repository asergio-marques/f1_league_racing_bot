---
name: "close-out"
description: "Bring docs/wip-specs/, README.md and docs/how-to/ back in step with what was just built, and confirm the test suite is green, before reporting any work on this repo complete. Invoke at the end of every change that altered behaviour, a rule, or a decision — including decisions the user made in conversation."
argument-hint: "Optional: the area changed, e.g. 'image module' or 'signup wizard'"
---

# Close out a change

Run this **before** telling the user work is finished — not after they ask. Three sets of
documents carry the project's knowledge, and all of them go stale silently:

| Document | What it is | Who reads it |
|---|---|---|
| `docs/wip-specs/*.md` | **The source of truth for rules.** What the bot shall do. | The author, and every future session |
| `README.md` | **What a league sees.** Commands, behaviour, authoring conventions. | League admins and managers |
| `docs/how-to/*.md` | **The order to do a job in.** One guide per module, plus the core bot. Becoming the source of truth on behaviour and how to use it. | A league manager setting the bot up |
| `docs/design/*.md` | **Why the code is shaped as it is.** One file per module, and `framework.md` for the machinery under `framework/`: the structure, what was rejected, and the trade-offs. Source for intent, never for detail — where it and the code disagree about what the code *does*, the code wins and the file is corrected. It restates no functional rule, citing the wip-spec instead. | Whoever changes that module next |

`specs/NNN-*/` is **derived** — spec-kit's own output for one increment. Never hand-maintain
it, and never copy a rule into it that belongs in a wip-spec.

## The rule

Update by **what changed**, not by the fact that something did.

| What you changed | wip-spec | README | how-to |
|---|---|---|---|
| A new or altered rule the bot must follow | ✅ | only if a league can see it | if it changes a job a manager does |
| A decision the user made in conversation | ✅ **always**, save for work not being built yet (below) | if league-visible | if it changes a step or its order |
| A new command, parameter, or reply a user reads | ✅ | ✅ | ✅ in the owning module's guide |
| An authoring convention (template ids, asset names, file layout) | ✅ | ✅ | ✅ |
| Behaviour that was documented and is now different | ✅ | ✅ | ✅ |
| A changed prerequisite, permission, or order of steps | ✅ | ✅ | ✅ |
| Bug fix restoring documented behaviour | ❌ | ❌ | ❌ |
| The bot brought to a rule it did not follow yet | ❌ | where it describes the old behaviour | where it describes the old behaviour |
| Refactor, rename, test-only change, tidy-up | ❌ | ❌ | ❌ |

"Nothing to add" is a valid outcome for a refactor. It is **not** a valid outcome for a
change that altered a rule.

### Decisions made in conversation are the ones that go missing

This is the highest-value part of the rule. When the user answers a question — a poll, a
clarification, a "no, do it this way" — that answer is now a project rule, and the only
record of it is a chat log nobody will read again. Write it into the wip-spec in the same
session, in the document's own voice. The one exception is a decision about work not being built yet:
it goes into that work's issue, marked "decided" with the date, and into the wip-spec with the work.
Where no issue holds that work yet, draft one for the user's yes.

On 2026-08-12 the user introduced a generic `fallback.svg` per asset directory by answering
a spec question. It was built, tested and shipped. The wip-spec still said the field is
simply removed when no asset is found. That is the failure this skill exists to prevent.

## Updating a wip-spec

**Voice.** Formal and declarative — "shall", not "should" or "will". Bullets, nested one
level where a rule has parts. Present tense for what holds, future for what the bot does.

**State the decision, not the reasoning.** The specs record what was decided. Cut the why,
even where a nearby section keeps it. A short clause of justification is fine where a
reader would otherwise think the rule a mistake; a paragraph is not.

**Pitch it at what a league experiences:** declarative bullets, nested one level, a section per job.
The image module spec is the longest because a template is authored from it; its field tables are its
own and no pattern for another spec.

**Put it where it belongs.** These documents have a shape; follow it rather than appending.
The image module spec runs from the general to the particular: the outputs and the settings, what the
reviews report, then `## Templates`, `## Text`, `## Artwork`, `## What a picture shows`,
`## Posting a picture` and `## Previews`, then one `## X image generation` per kind of picture, with
its field table, what is drawn, when it is posted, when it cannot be drawn and its preview. A rule
that holds for every picture goes in a general section, once, and is cited by its number from the rest.

**Number every rule.** In every spec each rule carries a permanent number, `[COR-<section>-NNN]` in
core's. A new rule takes the number after the highest in its section, wherever it stands in it, and no
number is moved or given to another rule. `CLAUDE.md`, "Specification rules", says what becomes of a
rule withdrawn.

**Never correct it to match the bot on your own.** Some rules are ahead of the bot on purpose. Where
building showed a rule to be wrong, incomplete or missing, `CLAUDE.md`, "Specification rules", says how
that is settled: by an open issue, the one being worked included, or else by the user. Once it is
settled, write it into the document as part of the same task.

**Do not duplicate into `specs/`.** Write the rule once, in the wip-spec.

## Updating the README

**Voice.** Plain prose for a league admin who is not a developer. Bold lead-ins for
paragraphs (`**Naming.**`), tables for command parameters, `>` callouts for caveats.

**Be honest about what is live.** The README describes the bot as it is today, not as it is
planned. Where machinery exists but has nothing to act on yet, say so plainly — a reader
who trusts a claim that turns out to be aspirational stops trusting the rest.

**Cover the authoring conventions.** Anything a league must do for the bot to work —
filenames, template ids, asset aspect ratios, fonts — belongs here, because they cannot
read the wip-spec.

## Updating a how-to guide

**Voice.** Second person, plain prose, written for a league manager who is not a developer
and may not have read anything else. Short paragraphs with bold lead-ins, tables for
permissions and parameters, an opening paragraph saying what turning the thing on actually
gets you.

**A guide owns the *order* of a job.** Its value is the sequence — what to do first, what
cannot be done until something else is done. When a change alters that order, adds a step or
removes one, the guide is wrong even if every individual fact in it still holds.

**One module per guide.** `configuring-the-<module>.md` covers that module only. Core setup —
seasons, divisions, rounds, teams, seated drivers — is named as a prerequisite and linked to
`docs/how-to/configuring-the-core-bot.md`, never explained again. A finding about core
behaviour belongs in the core guide or the README, not in a module's guide.

**Restating a rule the README also carries is intended.** The guides are becoming the source
of truth on behaviour, so duplication between a guide and the README is not something to
prune. Do not delete a guide's prose on the grounds that the README owns the rule.

**Correct both documents.** While the change is part-made the README is still what a league
reads today. Where behaviour turns out to differ from what is written, fix the guide *and*
the README, not one of them.

**Check the glossary and the prerequisites, not just the steps.** Each guide opens with a
"note on N words" and a "Before you start". A renamed concept or a new dependency lands
there, and it is the part most easily missed.

**`test-mode.md` is not a league guide.** It is for maintainers, in a technical register.
Update it when the way test mode substitutes for a live season changes — not because a
league-facing guide changed.

## Then check

1. **Does the constitution still agree?** If the change altered a *governance* rule — one
   the constitution states — it must be amended too, via `/speckit-constitution`. Do not
   edit `.specify/memory/constitution.md` by hand; it carries a version bump and a sync
   impact report.
2. **Does the README claim anything that is no longer true?** Search it for the behaviour
   you changed, not just for the place you expect the text to be.
3. **Did the change alter the shape of a module?** A new service, a table, a different place
   where work is scheduled or a responsibility moved between layers goes in
   `docs/design/<module>.md`, or `docs/design/framework.md` for the framework. A decision
   that constrains one function belongs in that function's docstring, pinned by a named test
   where a later reader might tune it away — both, not either. A change inside the shape
   that already stands needs neither.
4. **Does any how-to guide claim anything that is no longer true?** Grep all of
   `docs/how-to/` for the command, setting or behaviour you changed — a guide other than the
   obvious one often mentions it in passing, and a module's guide can be stale about a
   prerequisite it only links to. Read the surrounding steps, not only the matching line: a
   guide can be wrong about the order while every sentence in it is individually true.
5. **Does a live end-to-end spec quote what changed?** Grep `tests/e2e/*.md` for every command,
   option, reply and post the change altered or removed. A spec step quotes them word for word,
   so a step that no longer matches `src/` is corrected in the same change, and a step the change
   made redundant is removed. For a new command or flow a live run should cover, first look for a
   step in **any** spec that already tests the principle, and extend it; add a step only where none
   does. A step checks a useful outcome or an error a league would act on, never a refusal's
   wording, and never quotes the change queue's acknowledgement (`tests/e2e/README.md`, "Writing or
   changing one").
6. **Did a decision get made in this session that is written down nowhere?** Re-read the
   session for the user's answers, not just your own edits.
7. **Is the test suite green?** Run `pytest tests/ -q` from the root of the checkout the work is
   in, behind the test lock, and report the result. Another session or agent may be running the
   suite on this host, and two at once sweep each other's schema templates and scratch: take the
   lock for every run, here and in step 8, as `fix-issue`'s "Running beside other sessions" gives
   the command. Every production change carries its unit tests with it; a change reported complete
   without a test run is not complete. Any failure is a real one until confirmed on a clean
   tree.
8. **What did the change do to coverage?** Where production code changed, measure coverage
   **before and after** — on the base branch (usually `main`) and on the finished branch — and
   compare them per module and for `src/` as a whole. Take the base-branch figures from a
   separate worktree, never by checking out over your work; for an issue, name it
   `.claude/worktrees/base-<N>`, so that parallel sessions' baselines never share one. Any run in a worktree, the branch's
   own included where it lives in one, goes with `PYTHONPATH=src`, so it measures that worktree's
   code and not the checkout the virtualenv was installed from. Run the two measurements one
   after the other, never at once (the suite's schema template is shared). The measured run
   doubles as the suite run for the branch:

   ```
   flock -E 75 -w 3600 /tmp/f1-pytest.lock env COVERAGE_CORE=sysmon PYTHONPATH=src python3 -m coverage run -m pytest tests/ -q -m "not rasteriser"
   python3 -m coverage combine -q
   python3 -m coverage json -q -o coverage.json
   python3 tools/coverage_by_module.py coverage.json
   ```

   A refactor, test-only or documentation change has nothing to compare; say so rather than
   measuring.

## Report what you did

State plainly which documents you touched and which you deliberately did not, with the
reason, and give the test suite result. Where production code changed, give coverage before
and after as one table — a row per module and one for `src/`, with statements and percentage on
each side and the change in points — and name any module that went down. Cover the wip-specs, the README **and** the how-to
guides — naming each one you checked and left alone. "No README or how-to change — this was a
refactor with no visible behaviour; `pytest tests/ -q` green" is a complete and useful
answer. Silence is not.

## Related standing guidance

- `docs/wip-specs/` is the source; `specs/` is derived.
- The how-to guides are becoming the source of truth on behaviour; a guide restating a
  README rule is intended, not duplication to prune.
- Specs state decisions, not rationale.
- A wip-spec found at odds with the bot is settled as `CLAUDE.md`, "Specification rules", says, never
  by a silent edit.
- Verify generated images as PNG, never as SVG in a browser — the rasteriser exposes
  bugs the browser hides.
