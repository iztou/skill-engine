"""Optional MCP stdio adapter. The process owner fixes the catalog and policy."""

import json


def _cooperative_tools(tool, query, chooser_only):
    choice = {"type": "string", "pattern": "^c2-[0-9a-f]{48}$"}
    reference = choice
    intro = ""
    actions = []
    if not chooser_only:
        reference = {"type": "string", "pattern": "^(?:p2|c2)-[0-9a-f]{48}$"}
        intro = "Use a probe reference with part=start to obtain proof. "
        actions.extend([
            tool("probe", "Check whether this host can read local skills. Pass the returned "
                 "probe reference to skill_choose before requesting candidates.", {}, []),
            tool("offer", "Route a task into independent groups. Pass the proof from skill_choose "
                 "to receive alternatives and follow-up references. Without proof, ambiguous groups "
                 "are skipped. Choose at most one implementation per group.",
                 {"query": query, "proof": {"type": "string", "pattern": "^q2-[0-9a-f]{48}$"}},
                 ["query"]),
        ])
    actions.extend([
        tool("choose", intro + "For an offered skill, use part=start to choose it, "
             "then request missing numbered parts or an index. "
             "Only references issued to this host are accepted.", {
                 "reference": reference,
                 "part": {"type": "string", "default": "start",
                          "pattern": "^(?:start|index(?::[1-9][0-9]{0,5})?|[1-9][0-9]{0,5})$"},
             }, ["reference"]),
        tool("decline", "Skip an unchosen group using any of its offered skill references. "
             "This closes every alternative in that group.", {"reference": choice}, ["reference"]),
    ])
    return actions


def serve(service, *, gateway=None):
    """Run until stdin closes. Keep SDK dependencies out of non-MCP commands."""
    try:
        import anyio
        from mcp import types
        from mcp.server.lowlevel import Server
        from mcp.server.stdio import stdio_server
    except ImportError as exc:
        raise RuntimeError("MCP requires the optional mcp>=1.12,<2 package") from exc

    server = Server("skill-engine")
    query = {
        "query": {"type": "string", "minLength": 1, "maxLength": 8192},
        "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 3},
    }

    def tool(action, description, properties, required):
        return types.Tool(
            name="skill_" + action,
            description=description,
            inputSchema={
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
            annotations=types.ToolAnnotations(
                readOnlyHint=gateway is None, destructiveHint=False, openWorldHint=False,
            ),
        )

    capabilities = {"type": "array", "items": {"type": "string"}, "maxItems": 64,
                    "description": "Optional complete list of capabilities reported by the current host"}
    tools = _cooperative_tools(tool, query["query"], gateway.chooser_only) if gateway is not None else [
        tool("search", "Rank available local skills by name, ID or task. Metadata only.",
             query, ["query"]),
        tool("route", "Select a local skill for a task. Set segmented=true for bounded context and "
             "skill_section follow-ups, or read=true for the raw guide. Never installs, enables or executes skills.",
             {**query, "capabilities": capabilities, "read": {"type": "boolean", "default": False},
              "segmented": {"type":"boolean", "default":False,
                            "description":"Return bounded context instead of the raw document. Continue with skill_section."}},
             ["query"]),
        tool("section", "Read a pinned part of an on-demand guide from a segmented route. "
             "Pass the same capabilities, if provided, and a part number or index.", {
                 "reference": {"type":"string", "pattern":"^s1-[0-9a-f]{72}$"},
                 "capabilities": capabilities,
                 "part": {"type":"string", "pattern":"^(?:index(?::[1-9][0-9]{0,5})?|[1-9][0-9]{0,5})$"}
             }, ["reference","part"]),
        tool("load", "Read one allowed local Markdown document by exact skill name or ID. "
             "Use a relative path and optional 1-based inclusive line range.",
             {"name": {"type": "string", "minLength": 1, "maxLength": 8192},
              "query": query["query"], "capabilities": capabilities,
              "implementation_id": {"type": "string", "description": "Pin to route implementation.id with the same query"},
              "file": {"type": "string", "default": "SKILL.md"},
              "lines": {"type": ["string", "null"], "pattern": "^[1-9][0-9]*:[1-9][0-9]*$"}},
             ["name"]),
        tool("doctor", "Summarize local catalog and policy health for this server.", {}, []),
    ]
    actions = {t.name: t.name.removeprefix("skill_") for t in tools}
    backend = gateway if gateway is not None else service

    @server.list_tools()
    async def list_tools():
        return tools

    # The SDK can include submitted values in JSON Schema errors. The cooperative
    # gateway enforces the same fixed fields and returns sanitized errors instead.
    options = {}
    if gateway is not None:
        from inspect import signature
        if "validate_input" in signature(server.call_tool).parameters:
            options["validate_input"] = False

    @server.call_tool(**options)
    async def call_tool(name, arguments):
        action = actions.get(name)
        if action is None:
            raise ValueError("Unknown skill tool")
        try:
            # Keep the MCP event loop responsive during disk I/O and local inference.
            result = await anyio.to_thread.run_sync(backend.call, action, arguments)
            text = json.dumps(result, ensure_ascii=False, allow_nan=False)
        except PermissionError:
            raise ValueError("Skill access denied by policy") from None
        except (ValueError, TypeError):
            raise ValueError("Invalid skill request, document or range") from None
        except Exception:
            # The SDK forwards exception text to clients. Avoid leaking local paths.
            raise RuntimeError("Skill Engine could not process this request") from None
        return [types.TextContent(type="text", text=text)], result

    async def run():
        async with stdio_server() as (reader, writer):
            await server.run(reader, writer, server.create_initialization_options())

    anyio.run(run)
