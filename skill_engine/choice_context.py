"""Budget complete pages, summaries and all instructions in UTF-8 bytes."""
from .hooks import Context
from .sections import body_of, excerpt, outline, rank, split_guide


def size(text):
    return len(text.encode())


def frame(name, text):
    return "".join(Context.frame(name, text)) if text.strip() else ""


def menu(group, reader):
    entries = []
    for option in group["candidates"]:
        label = f' · {option["label"]}' if option["label"] else ""
        ref = option["reference"]
        read = f"{reader} {ref} start" if ref else "already resident"
        entries.append(f'- {option["skill"]}{label}: {option["summary"]}\n  {read}')
    return frame(group["id"], (
        "Evaluate each task group independently. Choose at most one per group using the task and environment. "
        "Read a fitting guide before answering, otherwise skip this group. "
        "Use the exact reference and part=start.\n" + "\n".join(entries)
    ))


def pages_for(option):
    body = body_of(option.document["content"])
    if not body.strip():
        raise ValueError("empty guide body")
    return split_guide(body)


def render(option, pages, budget, *, prompt="", semantic=None, reader="", reference="", part="start"):
    """Return the complete frame and the 1-based list of pages included in it."""
    name = option.skill.name
    if option.label:
        name += " · " + option.label
    if part.startswith("index"):
        start = int(part.partition(":")[2] or 1)
        room = budget - size(frame(name, "Index")) - 16
        if room < 100:
            return "", []
        block = frame(name, outline(pages, start, min(room, 3000)))
        return (block, []) if size(block) <= budget else ("", [])
    if part != "start":
        number = int(part)
        if not 1 <= number <= len(pages):
            raise ValueError("part outside guide")
        text = frame(name, excerpt(pages, number - 1))
        return (text, [number]) if size(text) <= budget else ("", [])

    full = frame(name, "".join(page.text for page in pages))
    if size(full) <= budget:
        return full, list(range(1, len(pages)+1))
    order = rank(pages, prompt, semantic) if prompt else list(range(len(pages)))
    hint = f"Partial guide · {len(pages)} parts."
    if reference:
        hint += (f" Read missing details only as needed with {reader} {reference} N "
                 "(part=N, a number or index).")
    else:
        hint += " This host cannot load more pages."
    room = budget - size(frame(name, hint)) - 12
    if room < 0:
        return "", []
    # A page outranks the directory. Never displace a complete first page by
    # reserving more bytes for the outline than the caller has left.
    chosen = []
    for idx in order:
        if len(chosen) >= 2:
            break
        cost = size(excerpt(pages, idx)) + 2
        if cost <= room:
            room -= cost
            chosen.append(idx)
    chosen.sort()
    if not chosen:
        hint += " No complete section fits; use the index to choose a part."
        room = budget - size(frame(name, hint)) - 14
    if room >= 105:
        hint += "\nIndex: " + outline(pages, budget=min(room, 700))
    text = frame(name, "\n".join([hint, *(excerpt(pages, i) for i in chosen)]))
    if size(text) > budget:
        return "", []
    return text, [i+1 for i in chosen]
