"""Agent-specific observations and per-invocation policy. No writes."""
import os
from pathlib import Path
import tomllib

from .core import State
from .retrieval import norm

ALIASES = {"dsh": "deepseek_harness", "claude": "claude_code"}
SHARED = {"codex", "pi", "deepseek_harness", "cline", "warp", "opencode", "github_copilot"}
MODES = {"resident", "on_demand", "disabled"}


def agent_id(value):
    name = norm(value)
    if not name or not all(c.isalnum() or c in "_-." for c in name):
        raise ValueError("invalid agent ID")
    return ALIASES.get(name, name)


def profile(path, agent):
    if path is None:
        return {}
    with path.open("rb") as f:
        data = tomllib.load(f)
    if set(data) != {"agents"} or not isinstance(data["agents"], dict):
        raise ValueError("policy must contain [agents.NAME] tables")
    policies = {}
    for name, rules in data["agents"].items():
        identity = agent_id(name)
        if identity in policies or not isinstance(rules, dict):
            raise ValueError("duplicate or malformed agent profile")
        policies[identity] = {}
        for skill, mode in rules.items():
            if mode not in MODES or not norm(skill) or norm(skill) in policies[identity]:
                raise ValueError("invalid or duplicate skill policy")
            policies[identity][norm(skill)] = mode
    if agent not in policies:
        raise ValueError("agent missing from explicit policy")
    return policies[agent]


def codex_switches(config):
    try:
        with config.open("rb") as f:
            rules = tomllib.load(f).get("skills", {}).get("config", [])
        if not isinstance(rules, list):
            return None
        parsed = []
        for item in rules:
            if (not isinstance(item, dict) or type(item.get("enabled")) is not bool
                    or ("path" in item) == ("name" in item)):
                return None
            target = item.get("path", item.get("name"))
            if not isinstance(target, str) or not target:
                return None
            if "path" in item:
                if not Path(target).is_absolute():
                    return None
                target = Path(target).resolve()
            parsed.append((target, item["enabled"]))
        return parsed
    except FileNotFoundError:
        return []
    except (OSError, ValueError, AttributeError, RuntimeError):
        return None


class Policy:
    def __init__(self, manager, agent="generic", policy=None, *, workspace=None, project=None, registry=None):
        self.manager = manager
        self.agent = agent_id(agent)
        self.rules = profile(policy, self.agent)
        self.roots = []
        self.tools = {self.agent}
        self.switches = []
        if self.agent == "codex":
            home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
            self.switches = codex_switches(home / "config.toml")
            self.roots.append(home / "skills")
        if self.agent in SHARED:
            self.tools.add("agents_shared")
            self.roots.append(Path.home() / ".agents/skills")

        from .sources import SourceCatalog
        self.catalog = SourceCatalog(manager, self.agent, self.roots, self.tools, workspace, project, registry)

    def __call__(self, skill):
        if skill.id in self.manager.disabled:
            return State("disabled", "inactive_library")
        mode = self.rules.get(norm(skill.name))
        if mode == "disabled":
            return State("disabled", "policy_disabled")
        if self.switches is None:
            return State("unknown", "invalid_config")
        view = self.catalog.composition
        if view and view.active and skill.id == view.uid:
            # Both references live in this package. A denial of either member
            # cannot be bypassed by asking for the combined guide or a file.
            for name, uid in view.members.items():
                # An old user switch can still name a now-unlinked shared path.
                paths = {self.manager.paths[uid] / "SKILL.md", *(root / name / "SKILL.md" for root in self.roots)}
                if (uid in self.manager.disabled or self.rules.get(name) == "disabled"
                        or not next((on for key, on in reversed(self.switches) if key == name or key in paths), True)):
                    return State("disabled", "composition_member_disabled")
        deployment, error, _ = self.catalog.observe(skill)
        if error:
            reason = {"untrusted_path": "collision", "unavailable": "invalid_source"}.get(error, error)
            return State("unknown", reason, deployment)
        try:
            if skill.id in self.catalog.dynamic:
                documents = {base / "SKILL.md" for _, base, _, _ in self.catalog.dynamic[skill.id]}
                documents.update(src.path / "SKILL.md" for src, *_ in self.catalog.dynamic[skill.id])
            else:
                documents = {(self.catalog.base(skill.id) / "SKILL.md").resolve(strict=True)}
            if skill.id in self.catalog.selected and skill.id in self.manager.paths:
                documents.add((self.manager.paths[skill.id] / "SKILL.md").resolve())
        except (ValueError, OSError, RuntimeError):
            return State("unknown", "invalid_source")
        if skill.id not in self.catalog.dynamic:
            off = False
            for target, enabled in self.switches:
                if target == skill.name or target in documents:
                    off = not enabled
        else:
            off = any(not next((enabled for target, enabled in reversed(self.switches)
                                if target in (doc, skill.name)), True) for doc in documents)
        if off:
            # A user-level visibility switch only allows manual reference use
            # when a separate, explicit on-demand profile says so.
            if mode == "on_demand":
                return State(mode, "opt_in_reference", deployment)
            return State("disabled", "codex_disabled", deployment)
        if mode:
            return State(mode, "policy", deployment)
        if deployment == "linked":
            return State("resident", "observed_link", deployment)
        return State("on_demand", "library", deployment)
