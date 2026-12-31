"""Check clauses or run 'recombine' on public tasks with in-memory policy overlays."""
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_clause_roles as clauses
import check_relations as runner

CORPUS = runner.HERE / "quality" / "deliverables.tsv"
PUBLIC = runner.HERE / "quality" / "acceptance-v11.json"


def recombine():
    """Rotate by 17 instead of the standard 5. Score the family and number of groups."""
    rows = json.loads(PUBLIC.read_bytes())
    for language in ("zh", "en"):
        en = language == "en"
        tasks = [r for r in rows if r["language"] == language and r["group"] == "single"
                 and r["skill"] != "skill-discovery"]
        for i, a in enumerate(tasks):
            b = tasks[(i + 17) % len(tasks)]
            pair = a["skill"], b["skill"]
            if pair[0] == pair[1]:
                continue
            key = a["id"] + "+" + b["id"]
            first, second = (row["query"].rstrip("？.。?") for row in (a, b))
            start = first + (". " if en else "。")
            verify = ("Verify the result against the supplied examples and summarize discrepancies in a sentence."
                      if en else "请对照原始资料核实结果，用一句话总结差异。")
            style = ("Keep your answer to two sentences, in the style of an email." if en
                     else "回答请尽量简短，按邮件的格式写两句即可。")
            heading = "A separate project also needs this: " if en else "第三方项目另有一个任务，请另外处理："
            question = ("Which word follows the first word in the following instruction? " if en
                        else "下列句子的第一个字是什么？")
            reading = ("The card reads: " + first + ". How many lines are on this card?" if en else
                       "卡片上写着：" + first + "。请问这张卡上有几行文字？")
            for kind, text, expected in (
                ("single", first, pair[:1]), ("deny", first, pair[:1]), ("verify", start + verify, pair[:1]),
                ("style", start + style, pair[:1]), ("sibling", start + second, pair),
                ("headed", start + heading + second, pair),
                ("later", start + ("Also, " if en else "另外，") + second, pair),
                ("question", question + first, ()), ("reading", reading, ()),
            ):
                yield key, kind, expected, text, pair


def overlays(kind, pair):
    yield "", pair[:1] if kind in {"deny", "verify", "style", "headed", "later"} else ()


if __name__ == "__main__":
    if sys.argv[1:2] == ["recombine"]:
        sys.argv.pop(1)
        if sys.argv[1:2] in (["--public-v12"], ["--public-v13"]):
            version = sys.argv.pop(1).removeprefix("--public-")
            PUBLIC = PUBLIC.with_name(f"acceptance-{version}.json")
        with patch.multiple(runner, CORPUS=PUBLIC, cases=recombine, overlays=overlays):
            runner.main()
    else:
        with patch.object(clauses, "CORPUS", CORPUS), patch.multiple(runner, CORPUS=CORPUS, cases=clauses.cases):
            runner.main()
