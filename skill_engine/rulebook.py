"""Strictly validated package resources. A discovered guide cannot add or replace a rule."""

from hashlib import sha256
from importlib.resources import files
import json
import re

KNOWN = {"intents", "implementations", "candidate", "evidence", "aliases", "actions", "roles"}
NAME = re.compile(r"[a-z0-9][a-z0-9_+.-]{0,99}")
IDENT = re.compile(r"[a-z0-9][a-z0-9_+.-]{0,63}")


def require(condition):
    if not condition:
        raise ValueError("invalid packaged skill rule")


def parse(raw):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs))
        return result

    return json.loads(raw, object_pairs_hook=unique)


def resource(name):
    require(name in KNOWN)
    return files("skill_engine").joinpath("rules").joinpath(name + ".v1.json").read_bytes()


def load(name):
    return parse(resource(name))


def fingerprints():
    return {key: sha256(resource(key)).hexdigest() for key in ("intents", "implementations")}


def fields(data, *names):
    require(isinstance(data, dict) and set(data) == set(names))


def validate(data, *names):
    fields(data, "schema", *names)
    require(type(data["schema"]) is int and data["schema"] == 1)


def string(value, limit=120):
    require(isinstance(value, str) and value.strip() and len(value) <= limit and "\0" not in value)


def values(items, limit=80):
    require(isinstance(items, list) and 1 <= len(items) <= limit)
    for name in items:
        string(name)
    require(len(set(items)) == len(items))


def actions():
    """One short bilingual set per family, independent of installed source versions."""
    data = load("actions")
    validate(data, "examples")
    examples = data["examples"]
    require(isinstance(examples, dict) and 2 <= len(examples) <= 512)
    for name, rows in examples.items():
        require(NAME.fullmatch(name) and name != "skill-discovery")
        values(rows, 4)
        require(len(rows) == 4)
    return examples


def patterns(data):
    require(isinstance(data, dict) and 0 < len(data) <= 1024)
    compiled = {}
    for name, clauses in data.items():
        require(NAME.fullmatch(name) and isinstance(clauses, list) and 1 <= len(clauses) <= 64)
        compiled[name] = []
        for clause in clauses:
            require(isinstance(clause, list) and 1 <= len(clause) <= 10)
            terms = []
            for expression in clause:
                string(expression, 1024)
                try:
                    pattern = re.compile(expression)
                except re.error as exc:
                    raise ValueError(f"invalid expression for {name}") from exc
                require(pattern.search("") is None)
                terms.append(pattern)
            compiled[name].append(tuple(terms))
    return compiled


def intents(data):
    validate(data, "patterns", "hints", "ignore")
    require(isinstance(data["hints"], dict))
    for word, value in data["hints"].items():
        string(word)
        string(value)
    values(data["ignore"], 512)
    return patterns(data["patterns"]), data["hints"], set(data["ignore"])


def families(data, factory):
    validate(data, "families")
    require(isinstance(data["families"], dict) and data["families"])
    tasks, rules = {}, {}
    for name, group in data["families"].items():
        fields(group, "tasks", "rules")
        require(NAME.fullmatch(name) and isinstance(group["rules"], list) and 2 <= len(group["rules"]) <= 64)
        values(group["tasks"])
        tasks[name] = group["tasks"]
        labels, built = set(), []
        for item in group["rules"]:
            fields(item, "provider", "marker", "label", "agents", "phrases", "requires", "suffix")
            for key in ("provider", "label", "marker"):
                string(item[key])
            require(len(item["label"]) <= 100 and item["label"] not in labels)
            labels.add(item["label"])
            for key in ("agents", "requires", "suffix", "phrases"):
                require(isinstance(item[key], str))
            for key in ("agents", "requires"):
                ids = item[key].split()
                require(len(ids) <= 64 and all(IDENT.fullmatch(s) for s in ids))
            suffix = item["suffix"]
            require(
                not suffix
                or (suffix.startswith("/") and all(NAME.fullmatch(part) for part in suffix[1:].split("/")))
            )
            values(item["phrases"].split("|"))
            built.append(factory(**item))
        rules[name] = tuple(built)
    return tasks, rules
