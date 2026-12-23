"""Turns fresh test and measurement output into the numbers on the demo page.

Run from backend/, with /tmp/proof as the folder for the output:
    pytest --junitxml=/tmp/proof/junit.xml
    python -m scripts.measure_scans 25 > /tmp/proof/own.txt
    python -m scripts.evaluate_public ids PATH test 15 > /tmp/proof/ids.txt
    python -m scripts.evaluate_public pages PATH test > /tmp/proof/pages.txt
    (cd ../frontend && npm test > /tmp/proof/frontend.txt)
    python -m scripts.record_proof /tmp/proof
"""

import json
import re
import sys
from datetime import date
from pathlib import Path
from xml.etree import ElementTree

from scripts.record_demo import OUT, TRANSCRIPT


def service_tests(report: Path) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for case in ElementTree.parse(report).iter("testcase"):
        passed = not any(case.find(k) is not None for k in ("failure", "error", "skipped"))
        name = case.get("name").removeprefix("test_").replace("_", " ")
        groups.setdefault(case.get("classname").split(".test_")[-1], []).append({"name": name[0].upper() + name[1:], "passed": passed})
    return groups


def screen_tests(output: str) -> dict[str, int]:
    return {key: int(re.search(rf"^(?:#|ℹ) {word} (\d+)", output, re.M)[1]) for key, word in (("passed", "pass"), ("failed", "fail"))}


def own_documents(output: str) -> list[dict]:
    """The rows of measure_scans, in numbers of values."""
    rows = []
    for block in re.split(r"\n(?=(?:simple|real) layout)", output):
        head = re.match(r"\s*(simple|real) layout, (.+?): (\d+) values from (\d+) customers, ([\d.]+) s", block)
        if head:
            counts = {label.strip(): int(n) for label, n in re.findall(r"^  (\D+?)\s+(\d+)", block, re.M)}
            rows.append({
                "layout": head[1], "file": head[2], "values": int(head[3]), "customers": int(head[4]), "seconds": float(head[5]),
                "auto": counts["right, automatic"], "check": counts["right, to check"], "flagged": counts["wrong, flagged"],
                "silent": counts["WRONG, NOT FLAGGED"],
            })
    return rows


def public_documents(output: str) -> list[dict]:
    """The rows of evaluate_public ids, in percent."""
    rows = []
    for name, values, rest in re.findall(r"^(\S.*?) +(\d+) values +(.+)$", output, re.M):
        share = {label.strip(): float(n) for label, n in re.findall(r"([A-Za-z][A-Za-z, ]*?) ([\d.]+)%", rest)}
        rows.append({
            "name": name, "values": int(values), "auto": share["right, automatic"], "check": share["right, to check"],
            "flagged": round(share["wrong, flagged"] + share["empty"] + share["refused"], 1), "silent": share["WRONG, NOT FLAGGED"],
            "contradictions": int(re.search(r"contradictions: (\d+) flagged, 0 not", rest)[1]),
        })
    return rows


def pages_found(output: str) -> dict[str, float]:
    frames, *shares = re.search(r"^All +(\d+) frames +page found ([\d.]+)% +wrong area ([\d.]+)%", output, re.M).groups()
    return {"frames": int(frames), "found": float(shares[0]), "wrong": float(shares[1])}


def main(folder: str) -> None:
    def text(name: str) -> str:
        return (Path(folder) / name).read_text(encoding="utf-8")

    proof = {
        "date": date.today().strftime("%d.%m.%Y"), "tests": service_tests(Path(folder) / "junit.xml"), "frontend": screen_tests(text("frontend.txt")),
        "public": public_documents(text("ids.txt")), "pages": pages_found(text("pages.txt")), "levels": own_documents(text("own.txt")),
        "requests": sum(len(t["steps"]) for t in json.loads(TRANSCRIPT.read_text(encoding="utf-8"))),
    }
    (OUT / "proof.json").write_text(json.dumps(proof, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
