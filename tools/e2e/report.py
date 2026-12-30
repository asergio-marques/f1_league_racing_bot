"""The report of a run: each spec's result, each finding, and the verdict on a release candidate (#1224).

    ~/e2e-tests/reports/<date and time>-<tag or commit>/
        about.json      what was tested, by `python tools/e2e about`
        runs/           the folders of the runs, of which the newest of each spec counts
        verified.json   what the verifiers found, spec by spec
        changes.json    what the owner has changed of it since, where they have
        report.md, comment.md, drafts/, pictures.md     written here, from those

**It is worked out here and not by an agent,** from the runs' own records: a mismatch no finding covers, or a chosen
picture nobody looked at, is told as not judged. It can be written again at any time, as once the owner has
overruled a finding, and gives the same.

**A result** is `incomplete` where the spec has no script, was not run to its end or was not judged in full, `findings`
where anything was found, and `clean` otherwise.

**The verdict** is given on a candidate alone (`candidate.py`), and follows `CONTRIBUTING.md`, "Release candidates". It is
FAIL where the bot has a fault that the candidate's milestone admits. It is NO VERDICT where there is no such fault
and something keeps the run from showing that: a spec that is missing or incomplete, a step that could not be
judged, or a fault laid on the spec or the tool where the record does not show that the bot was right. Otherwise it
is PASS. A defect tracked on the milestone of a later release does not fail a candidate.
"""
from __future__ import annotations

import json
import re
import shutil
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import to_judge
from .run_folder import past_runs, still_going

ABOUT, VERIFIED, CHANGES = "about.json", "verified.json", "changes.json"

#: What may be changed of a finding, and what to. A type stands for anything of it.
CHANGEABLE: dict[str, tuple[Any, ...]] = {
    "blame": ("bot", "spec", "tool", "unknown"), "kind": ("defect", "feature-request"),
    "priority": ("Critical", "High", "Medium", "Low"), "status": ("new", "tracked", "regression"),
    "fit": (True, False, None), "bot_shown_right": (True, False), "dropped": (True, False),
    "issue": (int, None), "milestone": (str, None), "same_as": (str, None), "why": (str,),
}

#: Anybody's home folder, a Windows one as WSL has it included.
_HOMES = re.compile(r"(/mnt/[a-z]/Users|[A-Za-z]:\\Users|/home|/Users)[/\\][^/\\\s'\"`<>:,;)]+")

_BLAMED = {"bot": "the bot", "spec": "the spec", "tool": "the tool", "unknown": "not settled"}


@dataclass
class _Spec:
    """One spec of the run."""

    name: str
    asked: bool
    script: bool
    #: What was to be judged of its run, or None where it was not run.
    judged: dict[str, Any] | None = None
    folder: Path | None = None
    findings: list[dict[str, Any]] = field(default_factory=list)
    #: Why it is not complete, each in a sentence.
    lacking: list[str] = field(default_factory=list)
    looked_at: set[str] = field(default_factory=set)
    notes: list[str] = field(default_factory=list)

    @property
    def result(self) -> str:
        return "incomplete" if self.lacking else "findings" if self.findings else "clean"


def write(folder: Path) -> str:
    """Write the report of the run in *folder*, and give its opening: the verdict, where there is one, and each spec's
    result."""
    about = _read(folder / ABOUT)
    specs = [_spec(each, folder) for each in about["specs"]]
    _change(specs, _read(folder / CHANGES) if (folder / CHANGES).is_file() else {})
    for spec in specs:
        spec.lacking += [
            f"{_title(each)}: it is not settled what is to blame" for each in spec.findings if each["blame"] == "unknown"
        ]
    asked = [spec for spec in specs if spec.asked]
    verdict = _verdict(about, specs) if about["candidate"] else None

    drafts = folder / "drafts"
    shutil.rmtree(drafts, ignore_errors=True)
    for finding in _all(asked):
        if finding.get("draft") and not finding.get("same_as"):
            drafts.mkdir(exist_ok=True)
            _save(drafts / f"{finding['id']}.md", finding["draft"].strip() + "\n")
    _save(folder / "pictures.md", _pictures(asked))
    _save(folder / "report.md", _report(about, asked, verdict))
    (folder / "comment.md").unlink(missing_ok=True)
    if verdict:
        _save(folder / "comment.md", _comment(about, asked, verdict))
    opening = [f"{verdict[0]}: {about['candidate']['tag']}", *verdict[1]] if verdict else []
    return "\n".join([*opening, *(f"{spec.name}: {spec.result}" for spec in asked)])


def _spec(named: dict[str, Any], folder: Path) -> _Spec:
    """The spec *named* in what the run in *folder* is about, with what came of it."""
    spec = _Spec(named["name"], named["asked"], named["script"])
    commit = _read(folder / ABOUT)["commit"]
    if not spec.asked:
        return spec
    if not spec.script:
        spec.lacking.append("It has no script yet")
        return spec
    runs = past_runs(spec.name, runs=folder / "runs")
    if still_going(spec.name, runs=folder / "runs"):
        spec.lacking.append("A run of it is still going")
    if not runs:
        spec.lacking.append("It was not run")
        return spec
    spec.folder = runs[0]
    judged = spec.judged = to_judge.of(runs[0])
    if judged["commit"] != commit:
        spec.lacking.append(f"Its run tested another commit, {str(judged['commit'])[:12]}")
    if not to_judge.reached_its_end(judged):
        spec.lacking.append(f"Its run stopped after step {judged['steps_done']} of {judged['last_step'] or 'an unknown number'}")
    verified = _read(folder / VERIFIED)["specs"].get(spec.name) if (folder / VERIFIED).is_file() else None
    if verified is None:
        spec.lacking.append("Nobody has judged it")
        return spec
    if Path(verified["folder"]).name != runs[0].name:
        spec.lacking.append(f"Its newest run has not been judged, but another: {Path(verified['folder']).name}")
        return spec

    spec.findings = [{**each, "id": f"{spec.name[:2]}-{each['id']}", "spec": spec.name} for each in verified["findings"]]
    if len({finding["id"] for finding in spec.findings}) != len(spec.findings):
        for at, finding in enumerate(spec.findings, start=1):
            finding["id"] = f"{spec.name[:2]}-F{at}"
    spec.looked_at = {*verified["looked_at"]}
    spec.notes = verified["notes"]
    covered = {item for finding in spec.findings for item in finding["items"]}
    for each in judged["wrong"]:
        if each["id"] not in covered:
            spec.lacking.append(f"{_at(each['step'])}: no finding covers what went wrong there ({each['id']})")
    for each in judged["pictures"]:
        if each["id"] not in spec.looked_at:
            spec.lacking.append(f"{_at(each['steps'][0])}: nobody looked at the picture {each['file']} ({each['id']})")
    if not verified["log_read"]:
        spec.lacking.append("Nobody read the bot's log")
    spec.lacking += [f"{_at(each['step'])}: not judged. {each['why']}" for each in verified["not_judged"]]
    return spec


def _change(specs: list[_Spec], changes: dict[str, dict[str, Any]]) -> None:
    """Make the *changes*, by the finding's ID. One that is dropped is gone. One that is the same as another stays
    under its own spec, and what is changed of the other is changed of it.

    Raises `ValueError` for any that cannot be made.
    """
    known = {finding["id"]: finding for finding in _all(specs)}
    for id_, change in changes.items():
        if id_ not in known or not all(_may_be(what, value) for what, value in change.items()):
            raise ValueError(f"{CHANGES} has a change that cannot be made: {id_}: {change}")
        known[id_]["same_as"] = change.get("same_as")
    for id_, finding in known.items():
        if (same := finding.get("same_as")) and (same == id_ or same not in known or known[same].get("same_as")):
            raise ValueError(f"{CHANGES} has {id_} the same as {same}, which must be another finding, and not itself the same as one")
    for id_, finding in known.items():
        for each in (finding.get("same_as"), id_):
            if change := {what: value for what, value in changes.get(each or "", {}).items() if what != "same_as"}:
                finding.update(change, changed=True)
    for spec in specs:
        spec.findings = [finding for finding in spec.findings if not finding.get("dropped")]


def _may_be(what: str, value: Any) -> bool:
    """Whether *what* of a finding may be changed to *value*."""
    return any(type(value) is each if isinstance(each, type) else value is each or value == each and type(value) is type(each)
               for each in CHANGEABLE.get(what, ()))


def _all(specs: list[_Spec]) -> list[dict[str, Any]]:
    return [finding for spec in specs for finding in spec.findings]


# ── The verdict ───────────────────────────────────────────────────────────

def _verdict(about: dict[str, Any], specs: list[_Spec]) -> tuple[str, list[str]]:
    """The verdict on the candidate, and what it rests on, each in a line."""
    candidate = about["candidate"]
    if candidate["doubt"]:
        return "NO VERDICT", [f"This may not be the candidate. {candidate['doubt']}"]
    needed = {"00-base", about["critical_fix"]} if about["critical_fix"] else {spec.name for spec in specs}
    specs = [spec for spec in specs if spec.name in needed]
    if other := [
        spec.name for spec in specs
        if spec.judged and (spec.judged["commit"] != about["commit"] or spec.judged["uncommitted"])
    ]:
        return "NO VERDICT", [f"Not run on the candidate's commit: {', '.join(other)}"]

    # One that is the same as another counts all the same: twice the same fault decides no more than once, and
    # whoever says that two are one cannot take a fault out of the verdict by it.
    counted = _all(specs)
    let_pass = [
        f"{_title(each)}: not counted, as {_why_not(each, candidate)}"
        for each in counted if each["blame"] == "bot" and not _fails(each, candidate)
    ]
    if fails := [each for each in counted if _fails(each, candidate)]:
        return "FAIL", [*(f"{_title(each)}: {_weight(each)}" for each in fails), *let_pass]
    open_ = [f"{spec.name}: it was not asked for" for spec in specs if not spec.asked]
    open_ += [f"{spec.name}: {each}" for spec in specs for each in spec.lacking]
    for each in counted:
        if each["blame"] in ("spec", "tool") and not each["bot_shown_right"]:
            open_.append(f"{_title(each)}: laid on {_BLAMED[each['blame']]}, and the record does not show that the bot was right")
    if open_:
        return "NO VERDICT", [*open_, *let_pass]
    return "PASS", ["Every spec ran to its end, and nothing was found that fails this candidate", *let_pass]


def _fails(finding: dict[str, Any], candidate: dict[str, Any]) -> bool:
    """Whether *finding* is one the *candidate*'s milestone admits."""
    if finding["blame"] != "bot" or finding["status"] == "tracked" and _is_put_off(finding["milestone"], candidate["release"]):
        return False
    if finding["kind"] == "feature-request":
        return candidate["stage"] == 1 and bool(finding["fit"])
    return candidate["stage"] <= 2 or finding["priority"] == "Critical"


def _why_not(finding: dict[str, Any], candidate: dict[str, Any]) -> str:
    """Why *finding*, a fault of the bot's, does not fail the *candidate*."""
    if finding["status"] == "tracked" and _is_put_off(finding["milestone"], candidate["release"]):
        return f"#{finding['issue']} already tracks it on “{finding['milestone']}”"
    return f"{candidate['tag']} does not admit it: {_weight(finding)}"


def _is_put_off(milestone: str | None, release: str) -> bool:
    """Whether what stands on *milestone* has been left for after *release*. What is on none has not."""
    if not milestone:
        return False
    numbers = re.match(r"(\d+)\.(\d+)\.(\d+)", milestone)
    if numbers is None:
        return True
    return tuple(map(int, numbers.groups())) > tuple(map(int, release.split(".")))


# ── What is written ───────────────────────────────────────────────────────

def _report(about: dict[str, Any], specs: list[_Spec], verdict: tuple[str, list[str]] | None) -> str:
    candidate = about["candidate"]
    machines = [spec.judged["machine"] for spec in specs if spec.judged and spec.judged["machine"]]
    lines = [f"# End-to-end run: {candidate['tag'] if candidate else about['described']}", ""]
    if verdict:
        lines += [f"## {verdict[0]}", "", *(f"- {each}" for each in verdict[1]), ""]
    began = min((spec.judged["began"] for spec in specs if spec.judged and spec.judged["began"]), default=None)
    uncommitted = sorted({each for spec in specs if spec.judged for each in spec.judged["uncommitted"]})
    lines += [f"- **Commit:** `{about['commit'][:12]}` ({about['described']})"]
    if candidate and candidate["commit"] != about["commit"]:
        lines.append(f"- **The candidate's own commit:** `{candidate['commit'][:12]}`. Only the tests have changed since")
    if about["critical_fix"]:
        lines.append(f"- **For a Critical fix released on its own:** `00-base` and `{about['critical_fix']}` alone")
    if uncommitted:
        lines.append(f"- **Changes not committed:** {', '.join(f'`{each}`' for each in uncommitted)}")
    if began:
        lines.append(f"- **Run:** {began[:10]}, {began[11:16]} UTC")
    lines += [
        *(f"- **Machine:** {each['system']}, {each['processor']}, {each['memory']}; Python {each['python']}, "
          f"discord.py {each['discord.py']}, Inkscape {each['inkscape']}"
          for at, each in enumerate(machines) if each not in machines[:at]), "",
        "## Results", "", "| Spec | Result | Steps | Findings | Pictures looked at |", "|---|---|---|---|---|",
    ]
    for spec in specs:
        judged = spec.judged
        steps = f"{judged['steps_done']} of {judged['last_step'] or '?'}" if judged else "none"
        lines.append(
            f"| `{spec.name}` | **{spec.result}** | {steps} | {len(spec.findings)} | {_looked(spec)} |"
        )
    if lacking := [f"- `{spec.name}`: {each}" for spec in specs for each in spec.lacking]:
        lines += ["", "### Not run, or not judged", "", *lacking]

    lines += ["", "## Findings", ""]
    for finding in _all(specs):
        lines += _finding(finding)
    if not _all(specs):
        lines += ["None.", ""]
    lines += [
        "## Pictures", "", "Two that are the same to the byte count as one. The names of all are in `pictures.md`.", "",
    ]
    for spec in specs:
        if spec.judged:
            lines += [f"- `{spec.name}`: {_looked(spec)}. {_left_out(spec)}"]
    if passed_over := Counter(each["what"] for spec in specs if spec.judged for each in spec.judged["passed_over"]):
        lines += ["", "## Left out, as only a person needs it", "", *(f"- {each} ({many} times)" for each, many in passed_over.items())]
    if notes := [f"- `{spec.name}`: {each}" for spec in specs for each in spec.notes]:
        lines += ["", "## Notes", "", *notes]
    return "\n".join(lines) + "\n"


def _finding(finding: dict[str, Any]) -> list[str]:
    lines = [f"### {_title(finding)}", ""]
    if same := finding.get("same_as"):
        return [*lines, f"The same as {same}. Laid on {_BLAMED[finding['blame']]}; {_weight(finding)}.", ""]
    lines += [
        f"- **Expected:** {_inline(finding['expected'])}",
        f"- **What happened:** {_inline(finding['happened'])}",
        f"- **To blame:** {_BLAMED[finding['blame']]}. {_inline(finding['reason'])}",
        f"- **Known:** {_status(finding)}. {_inline(finding['compared_with'])}",
        f"- **Weight:** {_weight(finding)}",
    ]
    if finding["blame"] in ("spec", "tool"):
        lines.append(f"- **The record shows that the bot was right:** {'yes' if finding['bot_shown_right'] else 'no'}")
    if finding["evidence"]:
        lines.append(f"- **Evidence:** {'; '.join(_inline(each) for each in finding['evidence'])}")
    if finding.get("draft"):
        lines.append(f"- **Draft:** `drafts/{finding['id']}.md`")
    if finding.get("changed"):
        lines.append(f"- **Changed since it was judged:** {_inline(finding.get('why') or 'no reason was noted')}")
    return [*lines, ""]


def _comment(about: dict[str, Any], specs: list[_Spec], verdict: tuple[str, list[str]]) -> str:
    """What is posted on the candidate's commit, once the owner has agreed to it. Later runs read it to tell a
    regression."""
    candidate = about["candidate"]
    lines = [f"**{candidate['tag']}: {verdict[0]}**", "", *(f"- {each}" for each in verdict[1]), ""]
    if candidate["commit"] != about["commit"]:
        lines += [f"Run with the tests of {about['commit'][:12]}.", ""]
    lines += ["| Spec | Result |", "|---|---|", *(f"| `{spec.name}` | {spec.result} |" for spec in specs)]
    if findings := [each for each in _all(specs) if not each.get("same_as")]:
        lines += ["", *(f"- {_title(each)}: {_BLAMED[each['blame']]}, {_status(each)}" for each in findings)]
    return "\n".join(lines) + "\n"


def _pictures(specs: list[_Spec]) -> str:
    lines = ["# The pictures of the run", ""]
    for spec in specs:
        if spec.judged:
            looked = [each for each in spec.judged["pictures"] if each["id"] in spec.looked_at]
            left = [each for each in spec.judged["pictures"] if each["id"] not in spec.looked_at]
            lines += [f"## {spec.name}", "", "Looked at:", "", *([_file(each) for each in looked] or ["- none"]), ""]
            if left:
                lines += ["Chosen, and not looked at:", "", *(_file(each) for each in left), ""]
            lines += ["Not chosen:", "", *([_file(each) for each in spec.judged["pictures_left_out"]] or ["- none"]), ""]
    return "\n".join(lines)


def _file(picture: dict[str, Any]) -> str:
    return f"- `{picture['file']}`" + (f", the same as {len(picture['same'])} more" if picture["same"] else "")


def _looked(spec: _Spec) -> str:
    if spec.judged is None:
        return "none"
    chosen, left = spec.judged["pictures"], spec.judged["pictures_left_out"]
    return f"{sum(each['id'] in spec.looked_at for each in chosen)} of {len(chosen) + len(left)}"


def _left_out(spec: _Spec) -> str:
    """The pictures nobody was to look at, by kind and step."""
    kinds: dict[str, list[int]] = {}
    for each in (spec.judged or {})["pictures_left_out"]:
        kinds.setdefault(each["kind"], []).extend(each["steps"])
    return "Not looked at: " + "; ".join(
        f"{kind.replace('_', ' ')} (steps {', '.join(map(str, sorted({*steps})))})" for kind, steps in sorted(kinds.items())
    ) if kinds else "None was left out"


def _title(finding: dict[str, Any]) -> str:
    return f"{finding['id']}, {finding['spec']} {_at(finding['step']).lower()}, {finding['title']}"


def _at(step: int | None) -> str:
    return "The whole run" if step is None else f"Step {step}"


def _status(finding: dict[str, Any]) -> str:
    where = f" (#{finding['issue']}{', ' + finding['milestone'] if finding['milestone'] else ''})" if finding["issue"] else ""
    return {"new": "new", "tracked": "already tracked", "regression": "a regression"}[finding["status"]] + where


def _weight(finding: dict[str, Any]) -> str:
    if finding["kind"] == "feature-request":
        return f"feature request, {'fit' if finding['fit'] else 'not fit'} for this candidate"
    return f"defect, {finding['priority']}"


def _inline(text: str) -> str:
    return " ".join(text.split())


def _read(path: Path) -> dict[str, Any]:
    held: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return held


def _save(path: Path, text: str) -> None:
    """Write *text* to *path*, without the home folders that name whoever ran it, on this machine or another."""
    path.write_text(_HOMES.sub("~", text.replace(str(Path.home()), "~")), encoding="utf-8")
