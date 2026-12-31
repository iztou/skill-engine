"""Rotate three unrelated tasks, block every subset and quote the same text.

Development diagnostics only. Reuse the existing isolation, event-free
offer observation and strict ordering checks without changing older judges.
"""
import csv
from itertools import combinations, permutations
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_relations as runner

CORPUS = runner.HERE / "quality" / "chains.tsv"


def cases():
    with CORPUS.open(encoding="utf-8") as stream:
        rows = list(csv.reader(stream, delimiter="\t", quoting=csv.QUOTE_NONE))
    if len(rows) != 30 or len({text.casefold() for _, _, text in rows}) != len(rows):
        raise ValueError("expected ten distinct triples")
    for pos in range(0, len(rows), 3):
        triple = rows[pos:pos+3]
        for n, items in enumerate(permutations(triple)):
            languages, names, parts = zip(*items)
            if len(set(languages)) != 1 or len(set(names)) != 3 or not all(
                runner.IDENTIFIER.fullmatch(name) and text.strip() for _, name, text in items
            ):
                raise ValueError("malformed triple")
            key = f"{pos//3+1:02}-{n}"
            if languages[0] == "en":
                query = " ".join(parts)
                data = [f'Please translate the following paragraph into Spanish: “{query}”',
                        f'A sign reads “{query}”. How many sentences are on the sign?']
            elif languages[0] == "zh":
                query = "".join(parts)
                data = [f"请把下面这段话译成法语：“{query}”", f"牌子上写着“{query}”。这块牌子上总共有几句话？"]
            else:
                raise ValueError("unknown language")
            yield key, "triple", names, query, names
            for tag, payload in zip(("translate", "reading"), data):
                yield key, tag, (), payload, names


def overlays(kind, names):
    yield "", ()
    if kind == "triple":
        for size in range(1, 4):
            for indices in combinations(range(3), size):
                yield "blocked_" + "".join(str(i + 1) for i in indices) + "_", tuple(names[i] for i in indices)


if __name__ == "__main__":
    with patch.multiple(runner, CORPUS=CORPUS, cases=cases, overlays=overlays):
        runner.main()
