"""What is left to judge of a run once it is over, taken from its folder alone (#1224).

The scripts say what did not match, and never why. Whoever judges a run is given two numbered lists: everything that
was wrong, `W1` on, and the pictures to look at, `P1` on. `report.py` then holds the judgement against the same lists,
so that nothing left out goes unnoticed.

**Not every picture is looked at,** and which are is settled here by rule, the same on every machine. Two that are the
same to the byte count as one. Chosen are:

- each whose words no script has read;
- each that its spec asks somebody to look at;
- each of a step where something was wrong;
- of the others, a few that between them show, for every kind of picture: each size and division it came in, each
  part both shown and left blank, each colour, each file of artwork in each place, and its longest text.

What gets through is a picture that looks wrong only with one mix of values that no chosen picture has. The list names
every picture left out.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Hashable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .fake_discord.messages import png_size
from .pictures import drawing_of
from .run_folder import RECORD

#: The file in a run's folder that holds the lists.
NAME = "to_judge.json"

_AT_STEP = re.compile(r"step (\d+): ")


@dataclass
class _Picture:
    """A picture that came, and every file that holds the same one."""

    files: list[str]
    steps: list[int]
    kind: str
    features: set[Hashable]
    #: The longest text in it.
    longest: int
    why: list[str] = field(default_factory=list)


def of(run: Path) -> dict[str, Any]:
    """What is to be judged of the run in the folder *run*: the lists written as it ended, or, where it was cut short
    before that, lists made now."""
    written = run / NAME
    return json.loads(written.read_text(encoding="utf-8")) if written.is_file() else write(run)


def write(run: Path) -> dict[str, Any]:
    """Make the lists of the run in the folder *run*, write them there, and give them."""
    record = _record(run)
    done = [line for line in record if line["kind"] == "step done"]
    begun = [line for line in record if line["kind"] == "step"]
    result = record[-1] if record and record[-1]["kind"] == "result" else None
    about = record[0] if record and record[0]["kind"] == "run" else {}
    spec = begun[0]["spec"] if begun else None
    # A run cut short has no result, and what was wrong with each step it did is still in the record.
    texts = result["wrong"] if result else [
        f"{line['spec']} step {line['step']}: {each}" for line in done for each in line["wrong"]
    ]
    wrong = [{"id": f"W{at}", "step": _step_of(text, spec), "text": text} for at, text in enumerate(texts, start=1)]
    chosen, left = _choose(run, done, {each["step"] for each in wrong})
    judged = {
        "spec": spec, "began": record[0]["at"] if record else None, "ended": record[-1]["at"] if result else None,
        "finished": bool(result and result["finished"]),
        "commit": about.get("commit"), "uncommitted": about.get("uncommitted", []),
        "machine": about.get("machine"), "partial": "partial" in about,
        "steps_done": len(done), "last_step": begun[0].get("last") if begun else None,
        "wrong": wrong, "pictures": chosen, "pictures_left_out": left,
        "passed_over": [{"step": line["step"], "what": each} for line in done for each in line["passed_over"]],
    }
    (run / NAME).write_text(json.dumps(judged, ensure_ascii=False, indent=1), encoding="utf-8")
    return judged


def reached_its_end(judged: dict[str, Any]) -> bool:
    """Whether the run whose lists are *judged* went from its first step to its last, whatever was wrong on the way."""
    return bool(judged["finished"] and not judged["partial"] and judged["steps_done"] == judged["last_step"])


def _record(run: Path) -> list[dict[str, Any]]:
    """The lines of the run's record. The last of one that was killed may be cut off."""
    lines = []
    path = run / RECORD
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else ():
        try:
            lines.append(json.loads(line))
        except ValueError:
            break
    return lines


def _step_of(text: str, spec: str | None) -> int | None:
    """The step of *spec* that the fault *text* is about, or None where it is about the whole run."""
    found = _AT_STEP.match(text.removeprefix(f"{spec} "))
    return int(found[1]) if found else None


def _choose(
    run: Path, done: list[dict[str, Any]], wrong_steps: set[int | None],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The pictures to look at, each with why, and those left out."""
    found: dict[str, _Picture] = {}
    for line in done:
        read = set(line.get("words_checked", ()))
        for name in line["to_look_at"]:
            data = (run / "pictures" / name).read_bytes()
            picture = found.setdefault(hashlib.sha256(data).hexdigest(), _Picture([], [], "", set(), 0))
            if not picture.files:
                _describe(picture, name, data, run)
            picture.files.append(name)
            if line["step"] not in picture.steps:
                picture.steps.append(line["step"])
            if name not in read and "words" not in picture.why:
                picture.why.append("words")
            if name in line.get("to_be_seen", ()) and "asked" not in picture.why:
                picture.why.append("asked")
            if line["step"] in wrong_steps and "wrong" not in picture.why:
                picture.why.append("wrong")

    pictures = list(found.values())
    longest: dict[str, _Picture] = {}
    for picture in pictures:
        if picture.kind not in longest or picture.longest > longest[picture.kind].longest:
            longest[picture.kind] = picture
    for kind, picture in longest.items():
        picture.features.add((kind, "longest"))
    chosen = [picture for picture in pictures if picture.why]
    unseen = set().union(*(picture.features for picture in pictures)) if pictures else set()
    for picture in chosen:
        unseen -= picture.features
    while unseen:
        # The first of those that show the most is taken, so that every machine takes the same.
        best = max(pictures, key=lambda each: len(each.features & unseen))
        best.why.append("sample")
        chosen.append(best)
        unseen -= best.features

    listed = [
        {"id": f"P{at}", "file": picture.files[0], "steps": picture.steps, "why": [WHY[each] for each in picture.why],
         "same": picture.files[1:]}
        for at, picture in enumerate((each for each in pictures if each.why), start=1)
    ]
    return listed, [
        {"file": picture.files[0], "steps": picture.steps, "kind": picture.kind, "same": picture.files[1:]}
        for picture in pictures if not picture.why
    ]


#: Why a picture is looked at.
WHY = {
    "words": "no script has read its words", "asked": "its step asks somebody to look at it", "wrong": "something was wrong with its step",
    "sample": "it stands for others like it",
}


def _describe(picture: _Picture, name: str, data: bytes, run: Path) -> None:
    """Fill in what *picture*, first posted as the file *name* and holding *data*, shows."""
    kind = picture.kind = re.sub(r"^.*season\d+_|division\d+_|round\d+_|\.png$", "", name)
    division = re.search(r"division\d+", name)
    picture.features |= {(kind, "size", png_size(data)), (kind, "division", division and division[0])}
    drawing = drawing_of(data, run / "drawings")
    if drawing is None:
        return
    # The rows of a table are alike: what one shows stands for the others.
    for id_, words in drawing.words.items():
        picture.features.add((kind, "words", re.sub(r"\d+", "N", id_), bool(words)))
        picture.longest = max(picture.longest, len(words))
    picture.features.add((kind, "called off", bool(drawing.called_off)))
    picture.features |= {(kind, "colour", colour) for colour in drawing.colours.values()}
    picture.features |= {(kind, "image", re.sub(r"\d+", "N", id_), file) for id_, file in drawing.images.items()}
