"""Curated local implementation signatures. No guide text is interpreted as a rule.

TASKS finds a family. A Rule describes one implementation *within* that family.
Capabilities are host reports, never inferred from prompt text or a plugin's presence.
"""
from dataclasses import dataclass
from pathlib import Path
import re

from . import rulebook
from .retrieval import norm


@dataclass(frozen=True)
class Rule:
    provider: str
    marker: str          # Literal evidence in the local guide, not a query pattern.
    label: str
    agents: str          # Space-separated canonical agent IDs.
    phrases: str         # Alternative request phrases, separated by |.
    requires: str = ""   # Space-separated capability IDs, all required.
    suffix: str = ""     # Additional path constraint where a provider ships duplicates.


TASKS, RULES = rulebook.families(rulebook.load('implementations'), Rule)


def profile(name: str, path: Path, provider: str, text: str) -> dict | None:
    """Identify a unique local implementation, never infer one from age or size."""
    name = norm(name)
    if name not in RULES:
        return None
    header, sep, body = text.replace("\r\n", "\n").partition("\n---\n")
    if (not sep or not body.strip() or not header.startswith("---\n")
            or re.search(r"(?im)^disable-model-invocation\s*:\s*['\"]?(?:true|yes|on|1)\b", header)
            or "this catalogue entry advertises" in body.casefold()):
        return None
    if (path.is_symlink() or any((path / folder).is_symlink() for folder in ("scripts", "reference", "references", "data"))
            or any((folder / ".orphaned_at").exists() for folder in (path, *path.parents[:4]))):
        return None
    vendor = norm(provider.partition(" · ")[0])
    guide = norm(text)
    matches = [rule for rule in RULES[name] if norm(rule.provider) == vendor
               and rule.marker in guide and (not rule.suffix or path.as_posix().endswith(rule.suffix))]
    if len(matches) != 1:
        return None
    rule = matches[0]
    return dict(label=rule.label, agents=rule.agents.split(), intents=rule.phrases.split("|"),
                requires=rule.requires.split())
