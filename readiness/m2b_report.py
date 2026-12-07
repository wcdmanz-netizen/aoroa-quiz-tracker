"""How much of each MedMoodle 2026 paper the builder replicated in Brightspace test.

    python m2b_report.py     # reads data/out/m2b_result_*.json, writes data/m2b_report.md and data/m2b_report.json
"""
import json
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
papers, by_module, todo = [], defaultdict(Counter), []
for f in sorted((DATA / "out").glob("m2b_result_*.json")):
    r = json.loads(f.read_text(encoding="utf-8"))
    if "log" not in r:
        papers.append({"code": r["code"], "note": r.get("skipped") or r.get("error", "")})
        continue
    c = Counter(x["result"] for x in r["log"])
    for x in r["log"]:
        by_module[x.get("module", "?")][x["result"]] += 1
        if x["result"] in ("partial", "not replicated", "error"):
            todo.append({"code": r["code"], "unit": x.get("unit"), "name": x.get("name"), "module": x.get("module"), "result": x["result"], "detail": x.get("detail", "")})
    counted = sum(v for k, v in c.items() if k != "skipped")
    papers.append({"code": r["code"], "ou": r["ou"], "items": counted, **c,
                   "share": round(100 * (c["replicated"] + c["placeholder"]) / counted) if counted else None})

built = [p for p in papers if "items" in p]
tot = Counter()
for p in built:
    for k in ("replicated", "placeholder", "partial", "not replicated", "error"):
        tot[k] += p.get(k, 0)
n = sum(tot.values())
lines = ["# MedMoodle 2026 → Brightspace test: what the builder replicated", "",
         f"{len(built)} papers built, {n} Moodle items. Replicated automatically: **{tot['replicated']}** ({round(100 * tot['replicated'] / n) if n else 0}%). "
         f"Quiz placeholders: {tot['placeholder']}. Partly: {tot['partial']}. Not yet: {tot['not replicated']}. Errors: {tot['error']}.", "",
         "## By kind of Moodle item", "", "| Moodle item | Replicated | Placeholder | Partly | Not yet | Error |", "|---|---:|---:|---:|---:|---:|"]
for m, c in sorted(by_module.items(), key=lambda kv: -sum(kv[1].values())):
    lines.append(f"| {m} | {c['replicated']} | {c['placeholder']} | {c['partial']} | {c['not replicated']} | {c['error']} |")
lines += ["", "## By paper", "", "| Paper | Items | Replicated | Placeholder | Partly | Not yet | Error | Share done |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
for p in papers:
    if "items" in p:
        lines.append(f"| {p['code']} | {p['items']} | {p.get('replicated', 0)} | {p.get('placeholder', 0)} | {p.get('partial', 0)} | {p.get('not replicated', 0)} | {p.get('error', 0)} | {p['share']}% |")
    else:
        lines.append(f"| {p['code']} | – | | | | | | {p['note']} |")
lines += ["", "## Left for a person or a later loop", "", "| Paper | Unit | Item | Moodle type | Status | Why |", "|---|---|---|---|---|---|"]
for t in todo:
    cell = lambda s: str(s or "").replace("|", "/")
    lines.append(f"| {t['code']} | {cell(t['unit'])} | {cell(t['name'])} | {t['module']} | {t['result']} | {cell(t['detail'])} |")
(DATA / "m2b_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
(DATA / "m2b_report.json").write_text(json.dumps({"totals": tot, "papers": papers, "by_module": by_module, "todo": todo}, ensure_ascii=False, indent=1), encoding="utf-8")
print(lines[2])
