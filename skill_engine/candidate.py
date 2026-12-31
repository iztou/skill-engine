"""Optional bilingual retrieval profile. Never changes authorization or version selection."""

from functools import lru_cache
import re

from . import rulebook


@lru_cache(maxsize=1)
def patterns():
    data = rulebook.load("candidate")
    rulebook.validate(data, "patterns")
    return rulebook.patterns(data["patterns"])


# A narrower implementation or a named output wins over its subject matter for
# a single request. Preserve independent deliverables for explicit clarification.
NARROWER = {
    "meeting-notes": {"brainstorming", "email-drafter"},
    "sprint-planner": {"project-planner"},
    "technical-writer": {"understand-onboard"},
    "vue-testing-best-practices": {"vue", "vitest"},
    "vue-router-best-practices": {"vue"},
    "vue-best-practices": {"vue"},
    "vueuse-functions": {"vue"},
    "pinia": {"vue"},
    "gpui-kit-design-guides": {"gpui-kit"},
    "pixijs-scene-particle-container": {"pixijs-scene-container"},
    "pixijs-migration-v8": {"pixijs-application"},
    "pixijs-performance": {"pixijs-scene-container", "pixijs-scene-sprite"},
    "pixijs-assets": {"pixijs-scene-sprite"},
    "vercel-react-native-skills": {"vercel-react-best-practices"},
    "vercel-cli-with-tokens": {"deploy-to-vercel"},
    "understand-dashboard": {"understand"},
    "mcp-builder": {"systematic-debugging"},
    "plugin-creator": {"create-skill"},
    "receiving-code-review": {"code-reviewer"},
    "requesting-code-review": {"code-reviewer"},
}
INDEPENDENT = re.compile(
    r"同时|顺便|另外|再帮|并且|分别|还要|然后|此外|再写|以及另|并做|还需|"
    r"\b(?:also|independently|separately|secondly|and then|in addition|as well as)\b"
)


def match(query, compact, initial):
    extra = {
        name
        for name, rules in patterns().items()
        if any(all(p.search(query) or p.search(compact) for p in rule) for rule in rules)
    }
    found = initial | extra
    if len(found) > 1 and not INDEPENDENT.search(query):
        for key in found.copy():
            found.difference_update(NARROWER.get(key, ()))
    return found


def simple_text(query):
    return bool(
        re.search(
            r"只(?:需|做|要)?(?:改|修|调整|统一|校对|加上?|补上?)\s*(?:标点|标点符号|错别字|大小写|空格|格式|缩进)"
            r"|(?:译为|翻成|译成)(?:中文|英文|英语|汉语|日语|法语|德语|西班牙语)"
            r"|(?:只|仅)(?:要|需|做)?(?:翻译|摘录|转述|改写|复述|润色这句话)"
            r"|^(?:please )?(?:translate\b|fix (?:only )?(?:the )?(?:punctuation|spelling)\b|"
            r"convert (?:this |the )?(?:text|string) to (?:lower|upper)case\b)",
            query,
        )
    )
