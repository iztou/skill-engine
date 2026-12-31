# Monitoring, feedback and deployment recommendations

**English** · [简体中文](OBSERVABILITY.zh-CN.md) · [Documentation](README.md#documentation)

Use **Runtime & Tuning** to review activity and simulate policy changes for one agent at a time. In **Usage** and **Routing Log**, you can combine filters for agent, source, date, traffic type and feedback. The local routing log stores only metadata. It omits task text, commands, output and guide content. The workspace stores approved guide snapshots separately.

## Which records count toward recommendations?

In **Routing Log**, open **Details** to rate the result, flag a critical task or check the traffic type. If you select **Wrong skill** or **Missed skill**, you can also choose the expected skill from the existing library. Saving feedback leaves rules, models, deployment links and client settings unchanged.

| Traffic type | How requests get this label | Counts toward recommendations |
|---|---|---|
| Routine | New requests recorded since the upgrade, except those from the console debugger | Yes |
| Test | Trials or replays you explicitly mark as tests | No |
| Debug | Requests from **Routing Debugger**. You cannot reclassify them as routine. | No |
| Unclassified | Older requests with no traffic label at the time of the upgrade, or requests you explicitly mark as unclassified | No |

Mark external tests as **Test** when you run them in your regular workspace. The engine cannot tell from the task itself whether a request is a test. Isolated client tests and offline test suites use temporary workspaces by default.

Statistics include all traffic types by default. Select **Routine** to see the traffic used for recommendations. The log keeps the most recent 10,000 requests. When a record expires, its feedback and links to follow-up reads expire with it.

## How the engine prioritizes recommendations

Each agent needs routine traffic on at least 14 distinct local dates in the past 90 days. Repeat requests on the same day increase the request count only. The engine waits until the agent meets this threshold and issues no recommendations while routing is paused. It excludes unselected, unverifiable and disabled skills.

For each eligible skill with recorded matches, the first applicable rule wins.

| Priority | Category | Criteria |
|---|---|---|
| 1 | Core resident | The skill has a critical task flag, or it is currently resident and someone explicitly reported a missed match. |
| 2 | Overlap | Each description contains at least six distinct qualifying words or three-character sequences. The two sets have a Jaccard similarity of at least 0.82, and the other skill has more routine matches. |
| 3 | Low usage | The skill matched only once. Keep observing it. |
| 4 | Core resident | The skill matched on at least five distinct days, with no **Wrong skill** or **Unnecessary** feedback. It also has at least eight matches or at least 24,000 B of confirmed usage. |
| 5 | On demand | All other observed skills. Test them in isolation first. |

These initial thresholds are heuristics you can check against the records. Similar descriptions warrant a closer look. For **Wrong skill** or **Missed skill**, the critical task flag applies only to the skill explicitly named as expected. For **Unnecessary**, the flag has no effect on resident recommendations.

A host can invoke a skill directly and bypass the engine entirely. The console reports resident skills with no recorded activity separately as unknown. The engine excludes the `skill-discovery` entry point from classification. Routing counts alone cannot tell you how often a skill ran, whether the model followed its guidance or whether the task succeeded.

On-demand accuracy is the number of on-demand matches explicitly marked correct divided by the sum of all rated on-demand matches and reported misses that name the skill. Unrated requests receive no credit. If there are no qualifying samples, accuracy is unknown. Confirmed usage counts only initial injections and successful follow-up reads with receipts.

## Simulations and routine monitoring

- Choose **Simulate** next to a skill and enter a task. Compare the routing decisions and initial bytes attached under the current policy and a temporary override. Simulations respect pauses and disabled skills. They create no routing records, receipts or deployments. The simulation cannot measure the host's resident prompts, the model's native skill overhead or later reads.
- Hook, HTTP and MCP responses without an injection receipt appear as **Returned only** and do not count toward savings. Historical file reads are tracked separately from actual injections. If a desktop request expects a receipt, the console marks it missing after 60 seconds and updates the result if a valid receipt arrives later. Without a follow-up record, you cannot tell whether the model tried to read a section.
- **Shared runtime** shows the current process's model, cache sizes and hits, plus requests, contexts returned and errors for each agent. Latency uses the most recent 1,024 samples per agent. Routine routing metrics cover 90 days of routine workspace records. The machine tracks fail-open events, timeouts and per-request fallbacks in hourly buckets for the past 24 hours. Backups exclude these short-term counters.
- **Change log** keeps the 2,000 most recent confirmed actions involving source changes, policy edits, routing pauses and resumptions, or integration generation. The log omits review tokens, file paths, guide text and tasks. It cannot identify who edited a configuration manually outside the console.

## Local console API

Use the console's authenticated `POST /api/<operation>` endpoint. The model-facing API uses a separate `/v1/*` namespace.

| Operation | Request and response |
|---|---|
| `records`, `stats` | Optional filters include `traffic` (`normal`, `test`, `debug` or `unknown`) and `feedback` (one of the labels below). |
| `feedback` | Supply `agent,id,label` and optionally `expected,critical,traffic`. Set `label` to `correct`, `wrong`, `should_skip` or `missed`. An empty string clears the rating. |
| `mark_traffic` | Supply `agent,ids,traffic` with 1–200 IDs for a single agent. The console validates the entire batch. |
| `insights` | Supply `agent` to get active days, the observation threshold, feedback, receipts and recommendations. |
| `simulate` | Supply `agent,name,query,mode`. The only valid values for `mode` are `resident` and `on_demand`. |
| `audit` | Optionally supply `agent,limit,offset`. Each page holds up to 200 entries. |
| `debug` | Supply `agent,query` and optionally `read,capabilities,lexical`. The response explains the scores of visible candidates. |

Omit the corresponding parameter for any filter set to **All**. Only the selected workspace stores this data. Feedback goes into `events.sqlite` and administrative actions into `console.sqlite`. You decide separately whether to change a deployment.
