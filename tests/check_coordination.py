"""Hold the goal fixed. Vary whether a source exists, is requested, or is merely quoted.

Development contrasts only. Work prerequisites are returned first, including
when expressed after the request that consumes them.
"""
import csv
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_relations as runner

CORPUS = runner.HERE / "quality" / "coordination.tsv"


def cases():
    with CORPUS.open(encoding="utf-8") as stream:
        rows = list(csv.reader(stream, delimiter="\t", quoting=csv.QUOTE_NONE))
    if len(rows) != 12 or len({r[3] for r in rows}) != len(rows):
        raise ValueError("expected twelve distinct tasks")
    for i, (language, main, source, goal, step, reference, output) in enumerate(rows, 1):
        pair = (main, source)
        if main == source or not all(runner.IDENTIFIER.fullmatch(n) for n in pair):
            raise ValueError("invalid distinct targets")
        if language == "en":
            existing = f"{goal} based on the existing {reference}."
            deliver = f"{goal} once you've {step}. I need the {output} as well."
            front = f"Using the supplied {reference}, {goal[0].lower() + goal[1:]}."
            quoted = f"Translate this into French, preserving punctuation: “{deliver}”"
        elif language == "zh":
            existing = f"{goal}，参考已有的{reference}。"
            deliver = f"{goal}，在此之前请{step}。{output}也要给我。"
            front = f"根据已有的{reference}，{goal}。"
            quoted = f"把这段话原样翻译成日语，保留标点：“{deliver}”"
        else:
            raise ValueError("unrecognized language")
        yield str(i), "existing", pair[:1], existing, pair
        yield str(i), "front", pair[:1], front, pair
        yield str(i), "deliver", pair[::-1], deliver, pair
        yield str(i), "mention", (), quoted, pair


if __name__ == "__main__":
    with patch.multiple(runner, CORPUS=CORPUS, cases=cases):
        runner.main()
