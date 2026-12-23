"""Turns fresh test and measurement output into the numbers on the demo page.

Run from backend/:
    pytest --junitxml=/tmp/junit.xml
    python -m scripts.measure_scans 25 > /tmp/measure.txt
    (cd ../frontend && npm test > /tmp/frontend.txt)
    python -m scripts.record_proof /tmp/junit.xml /tmp/measure.txt /tmp/frontend.txt
"""

import json
import re
import sys
from datetime import date
from pathlib import Path
from xml.etree import ElementTree

from scripts.record_demo import OUT, TRANSCRIPT


def main(junit: str, measured: str, frontend: str) -> None:
    groups: dict[str, list[dict]] = {}
    for case in ElementTree.parse(junit).iter("testcase"):
        passed = not any(case.find(k) is not None for k in ("failure", "error", "skipped"))
        name = case.get("name").removeprefix("test_").replace("_", " ")
        groups.setdefault(case.get("classname").split(".test_")[-1], []).append({"name": name[0].upper() + name[1:], "passed": passed})

    levels = []
    for block in re.split(r"\n(?=(?:simple|real) layout)", Path(measured).read_text()):
        head = re.match(r"\s*(simple|real) layout, (.+?): (\d+) values from (\d+) customers, ([\d.]+) s", block)
        if head:
            count = lambda label: int(re.search(rf"  {label}\s+(\d+)", block)[1])
            names = re.search(r"'full_name': (\d+)", block)
            levels.append({
                "layout": head[1], "file": head[2], "values": int(head[3]), "customers": int(head[4]), "seconds": float(head[5]),
                "auto": count("right, automatic"), "check": count("right, to check"), "flagged": count("wrong, flagged"),
                "silent": count("WRONG, NOT FLAGGED"), "wrong_names": int(names[1]) if names else 0,
            })
    passed, failed = (int(re.search(rf"^(?:#|ℹ) {k} (\d+)", Path(frontend).read_text(), re.M)[1]) for k in ("pass", "fail"))
    proof = {
        "date": date.today().strftime("%d.%m.%Y"), "tests": groups, "levels": levels, "frontend": {"passed": passed, "failed": failed},
        "requests": sum(len(t["steps"]) for t in json.loads(TRANSCRIPT.read_text())),
    }
    (OUT / "proof.json").write_text(json.dumps(proof, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
