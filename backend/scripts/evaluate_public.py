"""Accuracy on public photos that nobody in this project made.

ids     DocXPand-25k (QuickSign, CC BY-NC-SA 4.0): passports and ID cards of invented countries and
        people, placed in backgrounds from real photos and scans. https://github.com/QuickSign/docxpand/releases
pages   SmartDoc 2015, challenge 1 (CC BY 4.0): real phone frames of paper pages on tables, with the
        page's corners. https://github.com/jchazalon/smartdoc15-ch1-dataset/releases

The data is not part of this repository; the first set may not be used commercially. Unpack it and run:

    python -m scripts.evaluate_public ids PATH/DocXPand-25k [valid|test] [cases per document type]
    python -m scripts.evaluate_public pages PATH/frames [tune|test]

In some of these ID documents the coded lines swap day and month of a date. Such a contradiction
has to be flagged; it is counted apart, because neither of the two dates is the right one.

Improve with "valid" and "tune" only. "test" shows how well that carries over to unseen pictures.
"""

from __future__ import annotations

import csv
import gzip
import json
import random
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from app.pipeline import run_pipeline
from app.pipeline.read import DocumentUnreadable
from app.reader.photo import find_page

TODAY = date(2023, 7, 1)  # when the set was made, so that most documents are still valid
LABELS = {"dob": "birth_date", "id_number": "document_number", "id_expiry": "expires"}
KINDS = {
    "PP_TD3_A": "Passport, French style", "PP_TD3_B": "Passport, Portuguese style", "PP_TD3_C": "Passport, Dutch style",
    "ID_CARD_TD1_A": "ID card, German style", "ID_CARD_TD1_B": "ID card, English style",
    "ID_CARD_TD2_A": "ID card, French style", "ID_CARD_TD2_B": "ID card, Spanish style",
}
OUTCOMES = ("right, automatic", "right, to check", "empty", "wrong, flagged", "WRONG, NOT FLAGGED")


# --- identity documents ---------------------------------------------------------

def _text(value: str | list[str]) -> str:
    return " ".join(value) if isinstance(value, list) else value


def _values(document: dict, side: str) -> dict[str, str]:
    return {k: _text(v["value"]) for k, v in document["annotations"][0]["fields"][side].items() if v.get("value")}


def _coded(printed_date: str) -> str:
    return printed_date[8:10] + printed_date[3:5] + printed_date[0:2]


def _cases(root: Path, part: str, count: int) -> dict[str, list[tuple[list[Path], dict]]]:
    """For each document type: the pictures of one document (front, and back if there is one) and what is printed on it."""
    labels = json.loads((root / "labels" / "splits" / "classification_localization" / f"DocXPand-25k_{part}.json").read_text())
    everything = json.loads((root / "labels" / "DocXPand-25k.json").read_text())["documents"]
    full = {d["_id"]: d for d in everything}
    by_kind = defaultdict(list)
    for entry in labels["documents"]:
        picture = root / "documents" / full[entry["_id"]]["filename"]
        kind = picture.parent.name
        if not entry["_id"].endswith("-front") or kind not in KINDS or not picture.exists():
            continue
        printed = _values(full[entry["_id"]], "front")
        back = root / "documents" / kind / picture.name.replace("-front.jpg", "-back.jpg")
        other_side = full.get(entry["_id"].replace("-front", "-back"))
        zone = printed.get("mrz") or (_values(other_side, "back").get("mrz", "") if other_side else "")
        printed["contradicts"] = [f for f in ("dob", "id_expiry") if zone and _coded(printed.get(LABELS[f], "")) not in zone]
        by_kind[kind].append(([picture, back] if back.exists() else [picture], printed))
    pick = random.Random(part)
    return {kind: pick.sample(cases, min(count, len(cases))) for kind, cases in sorted(by_kind.items())}


def _letters(name: str) -> str:
    return re.sub(r"[^\w]", "", name.casefold())


def _is_right(field: str, value: str, printed: dict) -> bool:
    if field != "full_name":
        return value == printed.get(LABELS[field])
    given, family, second = (printed.get(k, "") for k in ("given_name", "family_name", "second_family_name"))
    return _letters(value) in {_letters(given + family), _letters(given + family + second)}


def _printed(field: str, printed: dict) -> str:
    if field in LABELS:
        return printed[LABELS[field]]
    return " ".join(printed[part] for part in ("given_name", "family_name", "second_family_name") if part in printed)


def _outcomes(case: tuple[list[Path], dict]) -> list[tuple[str, str, str]]:
    """(field, outcome, what was read) for one document."""
    pictures, printed = case
    wanted = ["full_name", *(f for f, label in LABELS.items() if label in printed)]
    try:
        fields = {f.id: f for f in run_pipeline(pictures, today=TODAY).fields}
    except DocumentUnreadable as e:
        return [(f, f"refused: {e.reason}", pictures[0].name) for f in wanted]
    out = []
    for name in wanted:
        field = fields[name]
        warned = field.status.value != "auto"
        if name in printed["contradicts"]:
            outcome = "contradiction, " + ("flagged" if warned else "NOT FLAGGED")
        elif _is_right(name, field.value, printed):
            outcome = OUTCOMES[1 if warned else 0]
        else:
            outcome = "empty" if not field.value else OUTCOMES[3 if warned else 4]
        out.append((name, outcome, f"{pictures[0].name}: {field.value!r}, printed {_printed(name, printed)!r}"))
    return out


def evaluate_ids(root: Path, part: str = "valid", count: str = "10") -> None:
    total, examples = Counter(), defaultdict(list)
    by_field: dict[str, Counter] = defaultdict(Counter)
    for kind, cases in _cases(root, part, int(count)).items():
        with ThreadPoolExecutor(2) as pool:
            found = [o for outcomes in pool.map(_outcomes, cases) for o in outcomes]
        tally = Counter(outcome.partition(":")[0] for _, outcome, _ in found)
        total += tally
        _print_row(KINDS[kind], tally)
        for field, outcome, detail in found:
            examples[f"{outcome}, {field}"].append(detail)
            by_field[field][outcome.partition(":")[0]] += 1
    _print_row("All", total)
    for field, tally in by_field.items():
        _print_row(f"  {field}", tally)
    for title, details in sorted(examples.items()):
        if not title.startswith(("right", "contradiction, flagged")):
            print(f"\n{title}: {len(details)}", *details[:4], sep="\n    ")


def _print_row(title: str, tally: Counter) -> None:
    values = sum(n for name, n in tally.items() if not name.startswith("contradiction"))
    print(f"{title:28}{values:5} values", *(f"{name} {100 * tally[name] / values:.1f}%" for name in (*OUTCOMES, "refused")),
          f"(contradictions: {tally['contradiction, flagged']} flagged, {tally['contradiction, NOT FLAGGED']} not)", sep="   ", flush=True)


# --- pages on a table -----------------------------------------------------------

def _overlap(a: list, b: list, size: tuple[int, int]) -> float:
    """Shared area divided by joint area, on a quarter-size copy with a border for corners outside the picture."""
    masks = []
    for corners in (a, b):
        mask = Image.new("1", (size[0] // 3, size[1] // 3))
        ImageDraw.Draw(mask).polygon([(x / 4 + 20, y / 4 + 20) for x, y in corners], fill=1)
        masks.append(np.asarray(mask))
    return float((masks[0] & masks[1]).sum() / max(1, (masks[0] | masks[1]).sum()))


def evaluate_pages(root: Path, part: str = "tune") -> None:
    """Two frames of each film. Papers 1 to 3 of each kind are for tuning, 4 and 5 for the test."""
    films = defaultdict(list)
    with gzip.open(root / "metadata.csv.gz", "rt") as table:
        for row in csv.DictReader(table):
            if (int(row["model_name"][-3:]) <= 3) == (part == "tune"):
                films[row["bg_name"], row["model_name"]].append(row)
    results = defaultdict(list)
    for (table_name, _), frames in films.items():
        for row in (frames[len(frames) // 4], frames[3 * len(frames) // 4]):
            picture = Image.open(root / row["image_path"])
            corners = find_page(picture)
            truth = [(float(row[f"{c}_x"]), float(row[f"{c}_y"])) for c in ("tl", "tr", "br", "bl")]
            results[table_name].append(None if corners is None else _overlap(corners, truth, picture.size))
    results["All"] = [r for rs in list(results.values()) for r in rs]
    for name, overlaps in results.items():
        found = [o for o in overlaps if o is not None]
        print(f"{name:14}{len(overlaps):4} frames   page found {100 * sum(o > 0.9 for o in found) / len(overlaps):.1f}%   "
              f"wrong area {100 * sum(o < 0.8 for o in found) / len(overlaps):.1f}%   left as it is {100 * (len(overlaps) - len(found)) / len(overlaps):.1f}%")


if __name__ == "__main__":
    commands = {"ids": evaluate_ids, "pages": evaluate_pages}
    if len(sys.argv) < 3 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    commands[sys.argv[1]](Path(sys.argv[2]), *sys.argv[3:])
