---
name: "close-out"
description: "Bring docs/specs/ and docs/how-to/ back in step with what was just built, and confirm the test suite is green, before reporting any work on this repo complete. Invoke at the end of every change that altered behaviour, a rule, or a decision — including decisions the user made in conversation."
argument-hint: "Optional: the area changed, e.g. 'image module' or 'signup wizard'"
---

# Close out a change

Run this **before** telling the user work is finished — not after they ask. Three sets of
documents carry the project's knowledge, and all of them go stale silently:

| Document | What it is | Who reads it |
|---|---|---|
| `docs/specs/*.md` | **The source of truth for rules.** What the bot shall do. | The author, and every future session |
| `docs/how-to/*.md` | **What a league is told:** behaviour, commands, and the order to do a job in. One guide per module, plus the core bot, each ending with a table of its commands. | League admins and managers |
| `docs/design/*.md` | **Why the code is shaped as it is.** One file per module, and `framework.md` for the machinery under `framework/`: the structure, what was rejected, and the trade-offs. Source for intent, never for detail — where it and the code disagree about what the code *does*, the code wins and the file is corrected. It restates no functional rule, citing the specification instead. | Whoever changes that module next |

`README.md` is an introduction to the project, not one of these: "Updating the README", below, says when it
changes.

## The rule

Update by **what changed**, not by the fact that something did.

| What you changed | specification | how-to |
|---|---|---|
| A new or altered rule the bot must follow | ✅ | if a league can see it |
| A decision the user made in conversation | ✅ **always**, save for work not being built yet (below) | if a league can see it |
| A new command, option, or reply a user reads | ✅ | ✅ in the owning module's guide, its "Commands" table included |
| An authoring convention (template ids, asset names, file layout) | ✅ | ✅, or in the `resources/` document that owns it |
| Behaviour that was documented and is now different | ✅ | ✅ |
| A changed prerequisite, permission, or order of steps | ✅ | ✅, and the README where the whole bot needs it |
| Bug fix restoring documented behaviour | ❌ | ❌ |
| The bot brought to a rule it did not follow yet | ❌ | where it describes the old behaviour |
| Refactor, rename, test-only change, tidy-up | ❌ | ❌ |

"Nothing to add" is a valid outcome for a refactor. It is **not** a valid outcome for a
change that altered a rule.

### Decisions made in conversation are the ones that go missing

This is the highest-value part of the rule. When the user answers a question — a poll, a
clarification, a "no, do it this way" — that answer is now a project rule, and the only
record of it is a chat log nobody will read again. Write it into the specification in the same
session, in the document's own voice. The one exception is a decision about work not being built yet:
it goes into that work's issue, marked "decided" with the date, and into the specification with the
work. Where no issue holds that work yet, draft one for the user's yes.

On 2026-08-12 the user introduced a generic `fallback.svg` per asset directory by answering
a spec question. It was built, tested and shipped. The specification still said the field is
simply removed when no asset is found. That is the failure this skill exists to prevent.

## Updating a specification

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

## Updating the README

The README introduces the project in a page or two: what the bot does and its modules, what it needs,
installing, starting and upgrading it, its Discord permissions and intents, and where to read on. It
changes only when one of those does. An upgrade a host has to act on goes under "Upgrading", naming the
version.

**Never write behaviour or a command into it.** It once grew to half a megabyte that way, a second copy
of every guide, and GitHub stopped showing its end.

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
behaviour belongs in the core guide, not in a module's guide.

**Be honest about what is live.** A guide describes the bot as it is today, not as it is planned. Where
machinery exists but has nothing to act on yet, say so plainly: a reader who trusts a claim that turns
out to be aspirational stops trusting the rest.

**Keep the "Commands" table in step.** Each guide ends with one, one row a command. A command added,
withdrawn, given another option or opened to other members changes its row. No test checks the table.

**Cover the authoring conventions.** Anything a league must do for the bot to work (filenames, template
ids, asset shapes, fonts) belongs in the image guide or in the two documents under `resources/`.

**Check the glossary and the prerequisites, not just the steps.** Each guide opens with a
"note on N words" and a "Before you start". A renamed concept or a new dependency lands
there, and it is the part most easily missed.

**`test-mode.md` is not a league guide.** It is for maintainers, in a technical register.
Update it when the way test mode substitutes for a live season changes — not because a
league-facing guide changed.

## Then check

1. **Does the constitution still agree?** If the change goes against a principle of
   `docs/constitution.md`, or makes one untrue, the pull request says so and why, and a principle that
   has to change is amended in it, on the user's decision. No rule of a single module goes there.
2. **Does the README still introduce the bot truly?** Only where the change touched what the bot needs,
   its installation or upgrade, its modules or its permissions.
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
5. **Does an end-to-end spec quote what changed?** Grep `tests/e2e/*.md` for every command,
   option, reply and post the change altered or removed. A spec step quotes them word for word,
   so a step that no longer matches `src/` is corrected in the same change, and a step the change
   made redundant is removed. **Its script in `tools/e2e/specs/` is changed with it**, where the spec names
   one, and that spec is then played: `python tools/e2e <spec>`, which says what does not match. For a new
   command or flow a run should cover, first look for a
   step in **any** spec that already tests the principle, and extend it; add a step only where none
   does. A step checks a useful outcome or an error a league would act on, never a refusal's
   wording, and never quotes the change queue's acknowledgement (`tests/e2e/README.md`, "Writing or
   changing one").
6. **Did a decision get made in this session that is written down nowhere?** Re-read the
   session for the user's answers, not just your own edits.
7. **Is the test suite green?** Run `pytest tests/ -q` from the root of the checkout the work is
   in, behind the test lock, and report the result. Another session or agent may be running the
   suite on this host, and two at once sweep each other's schema templates and scratch: take the
   lock for every run, here and in step 9, as `fix-issue`'s "Running beside other sessions" gives
   the command. Every production change carries its unit tests with it; a change reported complete
   without a test run is not complete. Any failure is a real one until confirmed on a clean
   tree.
8. **Does the linter pass?** Run `.venv/bin/python tools/lint` from the root of the checkout the work is
   in, and report the result, whatever the change touched: it reads the design files as well as the
   code. A breach is corrected, never listed or excused to make it pass. No test holds these rules, so
   a green suite says nothing of them. Where production code changed, run `.venv/bin/mypy` too.
9. **What did the change do to coverage?** Where production code changed, measure coverage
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
reason, and give the test suite's result and the linter's. Where production code changed, give coverage before
and after as one table — a row per module and one for `src/`, with statements and percentage on
each side and the change in points — and name any module that went down. Cover the specifications
**and** the how-to guides — naming each one you checked and left alone. "No specification or how-to
change — this was a refactor with no visible behaviour; `pytest tests/ -q` green" is a complete and useful
answer. Silence is not.

## Related standing guidance

- `docs/specs/` is the source for rules.
- The how-to guides are the source of what a league is told; the README only introduces the project.
- Specs state decisions, not rationale.
- A specification found at odds with the bot is settled as `CLAUDE.md`, "Specification rules", says,
  never by a silent edit.
- Verify generated images as PNG, never as SVG in a browser — the rasteriser exposes
  bugs the browser hides.
