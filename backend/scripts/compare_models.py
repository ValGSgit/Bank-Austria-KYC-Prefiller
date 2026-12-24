"""Does a language model find more in letters than the rules do?

Runs the 32 made-up letters in tests/letters.json through the rules alone, the model alone, and
the rules with the model filling the gaps, exactly as the application would.

    python -m scripts.compare_models                                              rules only
    python -m scripts.compare_models http://127.0.0.1:8080/v1 "name of the model"

Any server with the OpenAI chat format works, for example:  llama-server -m model.gguf --port 8080
"""

import json
import sys
import time
from pathlib import Path

from app.pipeline import load_questionnaire
from app.pipeline.extract import extract_rules
from app.pipeline.llm import LocalLLM
from app.pipeline.read import Line

FIELDS = ("full_name", "employer", "occupation")
SPECS = [f for f in load_questionnaire() if f["id"] in FIELDS]
LETTERS = json.loads((Path(__file__).resolve().parents[1] / "tests" / "letters.json").read_text(encoding="utf-8"))


def score(name: str, find) -> None:
    right = empty = wrong = unwarned = 0
    started = time.time()
    for letter in LETTERS:
        found = {c.field: c for c in find([Line("letter.pdf", "payslip", 1, n, t) for n, t in enumerate(letter["text"], 1)])}
        for field in FIELDS:
            c = found.get(field)
            if (c.value if c else None) == letter[field]:
                right += 1
            elif c is None:
                empty += 1
            else:
                wrong += 1
                unwarned += not c.note and c.method != "llm"
    seconds = (time.time() - started) / len(LETTERS)
    print(f"{name:32} right {right:3}   empty {empty:3}   wrong {wrong:3} ({unwarned} without a warning)   {seconds:6.2f} s per letter")


def main() -> None:
    if len(sys.argv) not in (1, 3):
        sys.exit(__doc__)
    score("rules", extract_rules)
    if len(sys.argv) == 3:
        model = LocalLLM(sys.argv[1], sys.argv[2], lambda _: None, lambda *_: None)

        def both(lines):
            found = extract_rules(lines)
            have = {c.field for c in found}
            return found + model.extract(lines, [s for s in SPECS if s["id"] not in have])

        score(f"{sys.argv[2]} alone", lambda lines: model.extract(lines, SPECS))
        score(f"rules, then {sys.argv[2]}", both)


if __name__ == "__main__":
    main()
