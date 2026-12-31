"""Rotate bilingual noun phrases, vary order and withhold either requested skill.

Public development control. Each standalone request and each coordinated
request is checked with four in-memory policies, then wrapped in text-only
questions. The pairings are fixed independently of the router output.
"""
import csv
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_relations as runner

CORPUS = runner.HERE / "quality" / "complements.tsv"


def cases():
    with CORPUS.open(encoding="utf-8") as stream:
        rows = list(csv.reader(stream, delimiter="\t", quoting=csv.QUOTE_NONE))
    if len(rows) != 24 or any(len({row[k].casefold() for row in rows}) != len(rows) for k in range(3)):
        raise ValueError("expected 24 distinct bilingual products and roles")
    for i, row in enumerate(rows):
        other = rows[(i + 5) % len(rows)]
        pair = row[0], other[0]
        if not all(runner.IDENTIFIER.fullmatch(name) for name in pair):
            raise ValueError("invalid role")
        for language, a, b in zip(("en", "zh"), row[1:], other[1:], strict=True):
            en = language == "en"
            key = f"{language}-{i+1:02d}"
            first = f"Please give me {a}." if en else f"请给我{a}。"
            both = f"We would like both {a} and {b}." if en else f"我需要{a}，也需要{b}。"
            reverse = f"I need {b} and {a}." if en else f"请准备{b}以及{a}。"
            for group, wants, text in (("single", pair[:1], first), ("both", pair, both),
                                       ("reverse", pair[::-1], reverse)):
                yield key + "-" + group, group, wants, text, pair
            for n, question in enumerate((
                f'Make the following request more polite: "{both}"' if en else f"把这句话改得客气一点：“{both}”",
                f"Translate into Italian: {reverse}" if en else f"请翻译成意大利语：{reverse}",
                f'Which letter comes first in "{first}"?' if en else f"“{first}”中出现的第一个字是什么？",
            )):
                yield f"{key}-mention-{n}", "mention", (), question, pair


if __name__ == "__main__":
    with patch.multiple(runner, CORPUS=CORPUS, cases=cases):
        runner.main()
