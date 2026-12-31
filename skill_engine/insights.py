"""Read-only deployment advice and what-if routing, scoped to one Agent."""

from collections import Counter, defaultdict
from contextlib import closing
from copy import copy
from datetime import datetime, timedelta
from pathlib import Path
import re

from .events import HITS
from .local_ipc import INITIAL_BYTES
from .observations import TRAFFIC
from .retrieval import norm, terms
from .sections import initial
from .workspace import WorkspaceView

DAYS = 14
WINDOW = 90


def features(description):
    """Conservative overlap evidence. Never infer equivalence from a name alone."""
    text = norm(description)
    if len(text) < 24:
        return set()
    words = {word for word in terms(text) if word.isascii() and len(word) >= 3}
    for group in re.findall(r"[\u3400-\u9fff]{3,}", text):
        words.update(group[i : i + 3] for i in range(len(group) - 2))
    return words if len(words) >= 6 else set()


def advise(skills, counts, days, labels, ready):
    observed, unknown = [], 0
    for item in skills:
        name, mode = item["name"], item["mode"]
        if name == "skill-discovery" or mode not in ("resident", "on_demand"):
            continue
        if not counts[name]:
            unknown += int(mode == "resident")
            continue
        observed.append(item)
    if not ready:
        return [], unknown
    # Only compare with an earlier, more frequently observed item. Never
    # recommend both members of a pair as the weaker alternative.
    seen, result = [], []
    for item in sorted(observed, key=lambda row: (-counts[row["name"]], row["name"])):
        name = item["name"]
        tokens = features(item["description"])
        peers = [
            n
            for n, words in seen
            if tokens
            and words
            and len(tokens & words) / len(tokens | words) >= 0.82
            and counts[n] > counts[name]
        ]
        if tokens:
            seen.append((name, tokens))
        hits, active = counts[name], len(days[name])
        wrong = labels[name]["wrong"] + labels[name]["should_skip"]
        outcomes = labels[name]
        reviewed = outcomes["reviewed"] + outcomes["missed"]
        reliability = round(outcomes["demand_correct"] * 100 / reviewed, 1) if reviewed else None
        confirmed = outcomes["cost"] if outcomes["measured"] else None
        if outcomes["critical"]:
            category, basis = "core", "critical"
        elif mode == "resident" and outcomes["missed"]:
            category, basis = "core", "missed"
        elif peers:
            category, basis = "overlap", "similar"
        elif hits == 1:
            category, basis = "low", "rare"
        elif active >= 5 and not wrong and (confirmed or 0) >= 4 * INITIAL_BYTES:
            category, basis = "core", "cost"
        elif hits >= 8 and active >= 5 and not wrong:
            category, basis = "core", "frequent"
        else:
            category, basis = "on_demand", "observed"
        result.append(
            dict(
                name=name,
                mode=item["mode"],
                category=category,
                hits=hits,
                days=active,
                basis=basis,
                critical=outcomes["critical"],
                confirmed_bytes=confirmed,
                measured=outcomes["measured"],
                missed=outcomes["missed"],
                reliability=reliability,
                reviewed=reviewed,
                peers=peers[:3],
                disputed=wrong,
                correct=labels[name]["correct"],
            )
        )
    return result, unknown


def overview(console, data):
    if set(data) != {"agent"} or data["agent"] not in console.work.agents():
        raise ValueError("expected a known agent")
    agent = data["agent"]
    activity, counts, days = set(), Counter(), defaultdict(set)
    reasons, labels, feedback = Counter(), defaultdict(Counter), Counter()
    traffic = dict.fromkeys(TRAFFIC, 0)
    today = datetime.now()
    start = today.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=WINDOW - 1)
    receipts = dict(pending=0, missing=0, confirmed=0)
    events = console.work.events
    with closing(events._connect()) as db:
        db.execute("BEGIN")
        rows = db.execute(
            """SELECT e.ts,e.decision,e.skill,e.reason,e.source,
                        COALESCE(f.traffic,'normal') AS traffic, f.feedback, f.expected, f.critical,
                        u.event_id AS measured, u.delivery_hash IS NULL AS confirmed,
                        u.injected_bytes+u.extra_bytes AS cost
                        FROM events e LEFT JOIN event_flags f ON f.event_id=e.id
                        LEFT JOIN context_usage u ON u.event_id=e.id
                        WHERE e.agent=? AND e.ts>=? AND e.ts<=?""",
            (agent, start.timestamp(), today.timestamp()),
        )
        for row in rows:
            kind = "debug" if row["source"] == "debug" else row["traffic"]
            traffic[kind] += 1
            if kind != "normal":
                continue
            day = datetime.fromtimestamp(row["ts"]).date()
            activity.add(day)
            name = row["skill"]
            if row["measured"] is not None:
                if row["confirmed"]:
                    receipts["confirmed"] += 1
                    labels[name]["cost"] += row["cost"]
                    labels[name]["measured"] += 1
                else:
                    receipts["pending" if today.timestamp() - row["ts"] < 60 else "missing"] += 1
            if row["critical"]:
                # A critical task may have selected the wrong skill. Attribute
                # that signal only to a confirmed or explicitly intended skill.
                target = name if row["feedback"] in (None, "", "correct") else row["expected"]
                if target and row["feedback"] != "should_skip":
                    labels[target]["critical"] += 1
            if row["feedback"]:
                feedback[row["feedback"]] += 1
                if row["feedback"] != "missed":
                    labels[name][row["feedback"]] += 1
                if row["decision"] == "select" and row["feedback"] != "missed":
                    labels[name]["reviewed"] += 1
                    labels[name]["demand_correct"] += int(row["feedback"] == "correct")
                if row["expected"] and row["feedback"] in {"wrong", "missed"}:
                    labels[row["expected"]]["missed"] += 1
            if row["decision"] in HITS and name:
                counts[name] += 1
                days[name].add(day)
            else:
                reasons[row["reason"]] += 1
    current = console.skills(agent)
    enough = len(activity) >= DAYS
    recommendations, unknown = advise(current["items"], counts, days, labels, enough and current["enabled"])
    statistics = events.stats(agent=agent, traffic="normal", days=WINDOW)
    return dict(
        agent=agent,
        window=WINDOW,
        required_days=DAYS,
        active_days=len(activity),
        ready=enough and current["enabled"],
        enabled=current["enabled"],
        traffic=traffic,
        feedback=dict(feedback),
        receipts=receipts,
        statistics=statistics,
        unobserved_resident=unknown,
        non_hits=[dict(reason=r, count=n) for r, n in reasons.most_common(8)],
        recommendations=recommendations,
    )


class Simulation(WorkspaceView):
    """Read-only projection retaining all existing policy and registration boundaries."""

    def __init__(self, root, agent, snapshot):
        super().__init__(root)
        self.agent = agent
        self.state = snapshot

    def snapshot(self, agent):
        if agent != self.agent:
            raise ValueError("simulation cannot switch agents")
        return self.state


def simulate(console, data):
    if (
        set(data) != {"agent", "name", "mode", "query"}
        or data["mode"] not in {"resident", "on_demand"}
        or data["agent"] not in console.work.agents()
    ):
        raise ValueError("invalid simulation")
    agent, name, mode, query = (data[k] for k in ("agent", "name", "mode", "query"))
    snapshot = console.work.snapshot(agent)
    current = console.skills(agent)
    match = [row for row in current["items"] if row["name"] == name]
    if (
        not snapshot["enabled"]
        or len(match) != 1
        or name == "skill-discovery"
        or match[0]["mode"] not in {"resident", "on_demand"}
    ):
        raise ValueError("a simulation cannot relax a disabled or invalid skill")
    from .source_registry import Registry
    from .workspace import Conflict

    service = copy(console.service)
    service.agent = agent

    def project(state):
        service.workspace = Simulation(console.work.root, agent, state)
        route = service.call("route", dict(query=query, read=True, limit=1), record=False)
        cost = 0
        if route["decision"] == "select":
            meta = {}
            desktop = agent == "codex"
            text = initial(
                service,
                route,
                query,
                Path(__file__).resolve().parents[1] / "engine",
                usage=meta,
                budget=INITIAL_BYTES if desktop else 6000,
                scoped=not desktop,
            )
            cost = len(text.encode())
        return dict(
            decision=route["decision"],
            reason=route["reason"],
            selected=route.get("selected", ""),
            initial_bytes=cost,
        )

    before = project(snapshot)
    rules = {**snapshot["rules"], norm(name): mode}
    after = project(dict(snapshot, rules=rules))
    if (
        snapshot != console.work.snapshot(agent)
        or current["revision"] != snapshot["revision"]
        or current["registry_revision"] != Registry.read(console.work).revision
    ):
        raise Conflict("policy changed during simulation")
    return dict(
        current=before,
        alternate=after,
        mode=mode,
        native_bytes=None,
        budget=INITIAL_BYTES if agent == "codex" else 6000,
        delta_bytes=after["initial_bytes"] - before["initial_bytes"],
    )
