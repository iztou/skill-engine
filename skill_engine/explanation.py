"""Project an already authorized debug result into small, non-persistent diagnostics."""

from .core import Skill, key
from .retrieval import named_intents, norm, positive_request, query_parts, terms


def _stage(result):
    reason = result["reason"]
    if reason.startswith("implementation_"):
        return "implementation"
    if result["decision"] == "blocked":
        return "policy"
    if reason in ("negated", "translation", "formatting"):
        return "filter"
    if reason == "no_match":
        return "none"
    matches = result.get("matches", [])
    if reason == "exact" or (matches and matches[0]["score"] == 10000):
        return "exact"
    if reason in ("semantic", "weak_semantic", "close_semantic") or any(
        m.get("similarity") is not None for m in matches
    ):
        return "semantic"
    if reason in ("intent", "multiple_candidates"):
        return "intent"
    return "lexical"


def _candidate(match, tokens, rules, hints, named):
    """Describe evidence visible in this match. Do not look up unreturned tags or guides."""
    name = norm(match["name"])
    words = terms(name)
    summary = norm(match.get("summary", ""))
    body = terms(summary)
    signals = set()
    matched = []
    similarity = match.get("similarity")
    bonus = None
    if similarity is not None:
        signals.add("semantic")
        # Rank scores are (similarity + capped lexical weight) * 100.
        bonus = round(match["score"] - similarity * 100, 4)
        if bonus > 0:
            signals.add("lexical_bonus")
    if match["score"] == 10000:
        signals.add("exact")
    else:
        for signal, names in (("rule", rules), ("hint", hints), ("named", named)):
            if name in names:
                signals.add(signal)
        for token in tokens:
            if token in words:
                signals.add("name")
            elif token in body or (token[0] >= "\u3400" and token in summary):
                signals.add("description")
            elif len(token) >= 4 and any(word.startswith(token) for word in words):
                signals.add("name_prefix")
            else:
                continue
            matched.append(token)
    return dict(
        id=match["id"],
        name=match["name"],
        mode=match["mode"],
        reason=match["reason"],
        score=match["score"],
        similarity=similarity,
        lexical_bonus=bonus,
        terms=matched[:12],
        signals=sorted(signals),
    )


def explain(service, params, result):
    """No second inference, catalog lookup, or event. Only visible matches can contribute."""
    stage = _stage(result)
    matches = result.get("matches", [])
    signals = {stage}
    if result.get("implementation"):
        signals.add("implementation")
    candidates = []
    if matches:
        raw = key(params["query"])
        query = raw if stage == "exact" else positive_request(raw)
        if raw != query:
            signals.add("negation_removed")
        tokens, rules = query_parts(query)
        # Suppress unrelated prompt words, long free-form clauses and standalone numbers.
        short = sorted(t for t in tokens if 2 <= len(t) <= 20 and not t.isnumeric())
        hints = {
            norm(name)
            for name, phrases in service.hints.items()
            if any(norm(phrase) in query for phrase in phrases)
        }
        visible = (Skill(m["id"], m["name"]) for m in matches)
        named = named_intents(visible, query)
        candidates = [_candidate(m, short, rules, hints, named) for m in matches]
        signals.update(candidates[0]["signals"])
    # Policy filtering happens after ranking. A hidden or truncated contender can
    # determine the actual decision, so never infer a decision from this difference.
    gap = round(matches[0]["score"] - matches[1]["score"], 4) if len(matches) > 1 else None
    return dict(
        decision=result["decision"],
        reason=result["reason"],
        stage=stage,
        terms=sorted({t for c in candidates for t in c["terms"]})[:12],
        signals=sorted(signals),
        margin=gap,
        margin_scope="visible",
        thresholds=dict(similarity=0.48, semantic_margin=4.5, intent_margin=50),
        candidates=candidates,
    )
