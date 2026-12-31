# Context usage

**English** · [简体中文](USAGE.zh-CN.md) · [Documentation](README.md#documentation)

Open **Usage** in the full console. If you have configured the Codex desktop hook, you can switch between the **Full text** and **Legacy 12,000 B cap** baselines and track follow-up reads. The standalone demo leaves hooks unregistered by default.

## Reading the numbers

The console counts only the UTF-8 bytes of skill content that Skill Engine delivers to Codex. These figures exclude model token counts, billing, retransmitted conversation history, tool protocol overhead and terminal wrappers.

| Metric | How the engine measures it |
|---|---|
| Source | The size of the original file read for each routing request, including YAML front matter. The summary adds up only measured records. |
| Initial injection | The complete `additionalContext` string the desktop hook successfully wrote, including delimiters, escaping, any required index and follow-up commands. Unconfirmed output is excluded. |
| Follow-up reads | Bytes returned by section reads or index lookups verified by `PostToolUse`. Each repeated read counts separately. Duplicate deliveries of the same receipt count once. |
| Actual total | Initial injection plus follow-up reads. |
| Full text | The entire guide from the same version, formatted for injection without front matter or truncation. Delimiters and escaping can make this slightly larger than the source file. |
| Legacy 12,000 B cap | The result of replaying the injection with the old 12,000-byte budget, including UTF-8-safe truncation and an omission marker. |
| Net savings | The selected baseline minus the actual total. The overall savings rate divides the total difference by the total baseline. If usage exceeds the baseline, the console shows the overage. |

Open a record to see the initial injection in green and follow-up reads in blue. Index lookups appear separately. Listing a section in the index does not mean the model loaded its contents. The details show up to 128 of the most recent follow-up reads, while the totals include every verified read.

The console fetches section titles only when you open the details and only if the guide is still authorized and its fingerprint matches. The original section numbers and byte counts remain available after a source changes, is disabled or becomes inaccessible.

A follow-up question can produce **No match** or **Ambiguous** and still lead to a read from the previous turn's skill. The console attributes that read to the original routing record and injection date. When it can identify the follow-up request uniquely, it links both records without counting the read twice.

A missing receipt means the engine observed no verifiable read. The model might have skipped the read, the output might have been truncated, the command might have changed, or the hook might have been disabled or timed out. Older records and other integrations that supply only a file size appear as **Unmeasured**. The console makes no savings estimate for them.

## Implementation and limits

- The [desktop entry point](desktop_entry.py) confirms the byte count after a successful write. The [usage module](skill_engine/usage.py) adds separate tables to `events.sqlite` and removes their entries as routing records age out of the 10,000-record window. The existing `events.bytes` and `stats.bytes` fields still report file size.
- For follow-up receipts in Codex, review [codex-section-receipt](codex-section-receipt) and configure it separately as a synchronous `PostToolUse` hook that matches Bash. Set a three-second timeout and let requests proceed on failure. Section commands in the read-only desktop sandbox neither write to the database nor connect to the long-running process. Codex passes Bash input and output to the local script, which exits early for unrelated calls. The [verifier](skill_engine/receipts.py) never runs the supplied command. It rechecks policy, version and actual output only for valid references from this project. Older 40-character references still support reads but lack usage measurement.
- The event database stores routing and usage metadata and the digests needed to link records and remove duplicate receipts. It omits task text, commands, output, guide content, section titles, raw session IDs and reusable section references. Codex keeps its own conversation and tool history separately. To stop only follow-up measurement, disable the `PostToolUse` hook above. Initial routing and section commands will still work.
- The local console's authenticated API provides a `usage` summary at `/api/stats`, filters for `loading`, `skill`, `provider` and `label` at `/api/records`, and individual record details at `/api/record`. This adds no remote service.
