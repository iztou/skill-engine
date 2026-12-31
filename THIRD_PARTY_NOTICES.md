# Third-party software and data

**English** · [简体中文](THIRD_PARTY_NOTICES.zh-CN.md)

Skill Engine is licensed under the [MIT License](LICENSE). The examples in
`examples/demo/skills/` and `tests/fixtures/skills/` are original project material.
The built-in routing rules and regression cases refer to product and skill names to test
interoperability. These names do not imply endorsement.

## Optional software

The base Python application runs on the standard library. The standalone
zipapp and wheel do not bundle the following packages or their dependencies.
When installed separately, they retain their own licenses and notices.

| Package | Purpose | Project |
| --- | --- | --- |
| NumPy | Vector operations | [numpy](https://pypi.org/project/numpy/) |
| ONNX Runtime | Local model inference | [onnxruntime](https://pypi.org/project/onnxruntime/) |
| Tokenizers | Local tokenization | [tokenizers](https://pypi.org/project/tokenizers/) |
| Model Context Protocol Python SDK | MCP server | [mcp](https://pypi.org/project/mcp/) |

## Bundled classifier

The source snapshot, wheel and zipapp include the project’s small linear
classifier in `skill_engine/rules/roles.v1.json` with int8 weights.
The source script `tools/train_roles.py` uses project action examples and
selected retired synthetic cases from v2 through v9. It excludes multi-task
cases, live user activity and the v14 and v15 evaluation sets. The MiniLM
model and tokenizer described below are separate downloads.

## Optional model

Semantic setup downloads [Xenova's ONNX conversion](https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/tree/2c4055b12046f11709e9df2c122e59ffbdc2f900)
of [sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2).
The tokenizer and model weights are downloaded separately and verified
against fixed digests. Neither is included in the source snapshot, wheel
or zipapp. Consult the model cards and applicable terms before redistribution.

## External skill libraries

Skills Manager, third-party agent applications, and upstream skill libraries
are separate projects. Importing or analysing a skill does not change its
license. Reports can contain local paths, descriptions and excerpts from the
input library. Review those contents and applicable notices before sharing
a report or a derived skill. No third-party skill library, personal
deployment database or original model conversation is distributed here.
