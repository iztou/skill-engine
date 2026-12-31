"""Development contrasts for already finished work, program behavior and derived deliverables."""
import csv
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_relations as runner

CORPUS = runner.HERE / "quality" / "clause_roles.tsv"


def cases():
    with CORPUS.open(encoding="utf-8") as stream:
        rows = list(csv.reader(stream, delimiter="\t", quoting=csv.QUOTE_NONE))
    if not rows or len({row[-1] for row in rows}) != len(rows):
        raise ValueError("empty or repeated clause test")
    for i, (kind, main, second, text) in enumerate(rows, 1):
        pair = (main, second)
        if main == second or not text or not all(runner.IDENTIFIER.fullmatch(n) for n in pair):
            raise ValueError("invalid control")
        want = {"ready": pair[:1], "behavior": pair[:1], "derived": pair, "mention": ()}
        yield str(i), kind, want[kind], text, pair
        if kind == "derived":
            for j, instruction in enumerate(READING["en" if text.isascii() else "zh"]):
                yield f"{i}-{j}", "mention", (), instruction + text, pair


READING = {
    "en": ("Condense this request to ten words: ",
           "All I want is the number of words in this passage. ",
           "Turn this note into a question without carrying out the task: ",
           "Spot any typos in the following sentence. ",
           "Do nothing except copy the next line exactly.\n",
           "Identify the verbs in the following instructions: "),
    "zh": ("只改错别字，不要替我执行，原文如下：",
           "请保留以下短文的意思，改成更礼貌的语气：",
           "把下文里的名词找出来，不要照做：",
           "把以下内容原样抄写，保留标点和大小写。",
           "请给下面这条需求补一个标题，只输出标题：",
           "找出下文中提到的动词，不需要执行这些操作："),
}


if __name__ == "__main__":
    with patch.multiple(runner, CORPUS=CORPUS, cases=cases):
        runner.main()
