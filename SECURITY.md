# Security and privacy

**English** · [简体中文](SECURITY.zh-CN.md) · [Documentation](README.md#documentation)

## Start with the local demo

The [offline demo](examples/demo/README.md) creates an isolated workspace in a temporary directory. By default, it leaves existing agents alone and registers no hooks. Analysis reads guides, references and attachment metadata without running scripts bundled with the skills. Once the host loads a guide, it still needs to review tool calls under its own permission model.

## What data can leave your machine?

| Activity | What happens to your data |
| --- | --- |
| Local analysis and search | Processing stays on your machine. The console and HTTP service bind to loopback. Other local processes may be able to access an unauthenticated HTTP service. Always set a dedicated `SKILL_ENGINE_TOKEN`. |
| Semantic search setup | Running `./setup.sh` without arguments downloads Python dependencies and the model. The `fetch_model.py` script downloads two model files from a pinned commit and verifies them. The engine never downloads a model automatically at runtime. |
| Upstream verification | The `--online` option checks candidate repositories and revisions on GitHub. Adding `--search-github` sends up to five skill names as search queries. For confidential work, use offline mode or a local Git clone. |
| Model requests | Guides returned by a hook, HTTP or MCP can enter the host model's context. Enabling `proxy` forwards the original request and selected context to the configured upstream provider. The `summary` mode shortens only the added context. The provider still receives the original messages. |
| Deployment and updates | Governance analysis runs separately from deployment. The composition pilot writes changes only after you specify a trusted manager executable, preview the changes and confirm them. Changes to a shared path affect every host that reads it. |

## What to keep private

- **Protect tokens and console URLs.** The console uses a temporary access token. Keep URLs containing tokens, loopback service logs, environment files and authentication headers out of issue reports. Configure the HTTP token and the proxy's local and upstream tokens separately. The [HTTP demo](examples/custom_agent/README.md) generates temporary values on each run.
- **Store workspaces and backups securely.** The routing log stores metadata. Approved guide snapshots, source registrations and version history may include guide text and absolute paths. Backups are unencrypted. Keep them in a directory private to your user account. When you stop using Skill Engine, follow the [standalone installation guide](PORTABLE.md) to handle the workspace, library and application separately.
- **Inspect exports before sharing them.** Full governance JSON, preferences, HTML, adapters and screenshots can reveal skill names, paths, deployments, source excerpts and environment details. Store them outside the repository whenever possible. Review both visible text and embedded data before publishing. Git ignore rules offer no protection for tracked files or files added by force.

## Reporting an issue

For ordinary bugs, include the version, operating system, installation method and minimal steps to reproduce the issue. Use the demo library if possible.

For security, privacy or credential concerns, open **Security and quality** in the project’s GitHub repository. If **Report a vulnerability** is available, follow [GitHub’s private reporting guide](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately) and send a redacted report. Otherwise use a private contact published by the maintainers. If none is listed, open a public issue asking only how to contact them privately. Keep the details, reproduction steps, raw logs, tokens and console URLs out of public discussions.
