# Reading long guides on demand

**English** · [简体中文](SEGMENTS.zh-CN.md) · [Documentation](README.md#documentation)

When a long guide matches, the engine can return the most relevant sections first. The host can then request more sections by number. Short guides usually fit in a single response. See [Context usage](USAGE.md) for measurement rules and the [section protocol](RUNTIME.md#section-protocol) for use across agents.

## How it works

The [desktop entry point](skill_engine/desktop.py) first selects an implementation that allows on-demand reads. The [section splitter](skill_engine/sections.py) looks for Markdown headings, paragraph breaks and code block boundaries. It ignores headings inside fenced code blocks.

Each section contains at most 3,000 bytes of source text. The splitter breaks oversized blocks at line boundaries where possible and splits very long lines at UTF-8 character boundaries. Section numbers, titles and escape sequences count separately. The engine rejects Markdown files larger than the local read limit of 96 KiB per file. This limit applies independently of the model's context budget.

The engine ranks sections using headings, term frequency in the body, the focus of the question and a local multilingual model. It falls back to text ranking if the guide has more than 64 sections or semantic scoring fails. The long-running process caches up to 24 sets of section vectors in memory. It never persists section text or user questions. Each hook invocation evaluates the current message independently, without reading session files to identify the previous turn's skill.

The context for a long guide includes a read-only command bound to the selected implementation. The model can run `./engine section REF N` to read section `N`, substitute `index` for `N` to list the sections, or use `index:31` to resume the list at section 31. The engine generates `REF`. Desktop sessions use the absolute path to the engine.

The command accepts no arbitrary paths, agent names or new questions. Each read rechecks the current Codex policy, source, runtime requirements and content fingerprint. Old references stop working when the source changes, authorization expires or routing is paused. A new routing request still requires a registered source that passes integrity checks. Content already in the conversation history stays there.

The console shows source file size, initial injection and follow-up reads separately. Reading a section creates no new routing event. Even if the hook reports **No match** or **Ambiguous** for a follow-up question, the model can still use an earlier reference. Verified follow-up reads appear in the original request's section details.

## Regression tests

From the source root, run `python3 -B -m unittest discover -s tests -p 'test_*section*.py'` to check section boundaries, permission checks and expired references.
