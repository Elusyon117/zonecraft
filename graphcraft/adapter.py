r"""zonecraft's facts for graphcraft-memory: turns a file hooks/graphcraft.ts left into one {nodes, edges} batch.

    py -I adapter.py conflicts FILE    a conflicts.py scan report (tools/pak/conflicts.py --json)
    py -I adapter.py crashes FILE      {"crashes": [{atMs, family, advice, message, mod}]}, newest first

graphcraft-memory runs this (never imports it) and checks the batch against vocabulary.json. Standard library only.
"""
import json
import re
import sys

MAX_CONFLICTS = 300


def base(path: str) -> str:
    return re.split(r"[\\/]", path.strip().rstrip("/\\"))[-1] or path


def conflicts(report: dict) -> dict:
    nodes, edges, seen = {}, [], set()

    def node(name, type_, desc=""):
        nodes.setdefault((type_, name.lower()), {"name": name, "type": type_, "description": desc})

    def edge(s, p, t):
        if s.lower() != t.lower() and (s.lower(), p, t.lower()) not in seen:
            seen.add((s.lower(), p, t.lower()))
            edges.append({"source": s, "predicate": p, "target": t})

    yours = {m.get("name", "").lower() for m in report.get("mods", []) if m.get("isYours")}
    live = [c for c in report.get("conflicts", []) if c.get("verdict") != "same" and len(c.get("mods") or []) >= 2]
    for c in live[:MAX_CONFLICTS]:
        what = str(c.get("what", ""))
        target = what.split(" › ")[0]
        asset = base(target)
        node(asset, "ASSET", f"{target}" if c.get("kind") != "cfg" else f"GameData {target}")
        mods = [m.get("name", "") for m in c["mods"] if m.get("name")]
        for m in mods:
            node(m, "MOD", "One of your mods." if m.lower() in yours else "An installed mod.")
            edge(m, "patches" if c.get("kind") == "cfg" else "overrides", asset)
        winner = mods[0]  # conflicts.py lists the winner first
        for other in mods[1:]:
            edge(winner, "wins_over" if c.get("verdict") == "wins" else "conflicts_with", other)
    return {"nodes": list(nodes.values()), "edges": edges}


def crashes(data: dict) -> dict:
    nodes, edges, seen = {}, [], set()
    for c in data.get("crashes", []):
        family = str(c.get("family") or "").strip()
        if not family or family == "Unknown":
            continue
        advice = str(c.get("advice") or "")
        nodes.setdefault(("CRASH_FAMILY", family.lower()), {"name": family, "type": "CRASH_FAMILY", "description": advice})
        links = []
        if c.get("mod"):
            nodes.setdefault(("MOD", c["mod"].lower()), {"name": c["mod"], "type": "MOD", "description": "One of your mods."})
            links.append((c["mod"], "crashed_with", family))
        for topic in sorted(set(re.findall(r"\b([a-z][\w-]*\.md)\b", advice))):
            nodes.setdefault(("KNOWLEDGE_TOPIC", topic), {"name": topic, "type": "KNOWLEDGE_TOPIC",
                                                          "description": f"zonecraft knowledge/{topic}"})
            links.append((family, "advice_in", topic))
        for s, p, t in links:
            if (s.lower(), p, t.lower()) not in seen:
                seen.add((s.lower(), p, t.lower()))
                edges.append({"source": s, "predicate": p, "target": t})
    return {"nodes": list(nodes.values()), "edges": edges}


def main(argv) -> int:
    if len(argv) != 2 or argv[0] not in ("conflicts", "crashes"):
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8-sig") as f:
        data = json.load(f)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(conflicts(data) if argv[0] == "conflicts" else crashes(data)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
