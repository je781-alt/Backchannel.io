"""Draft and score Backchannel's UN voting calls from the UN Digital Library CSV.

  python score_un.py           score the frozen calls with the newest file in data/
  python score_un.py draft F   (used once) create un_calls.json from file F
"""
import csv, glob, io, json, os, re, statistics, sys, zipfile
from collections import defaultdict


def load(path):
    if path.endswith(".zip"):
        z = zipfile.ZipFile(path)
        name = next(n for n in z.namelist() if n.endswith(".csv") and not n.startswith("__MACOSX"))
        f = io.TextIOWrapper(z.open(name), encoding="utf-8-sig")
    else:
        f = open(path, encoding="utf-8-sig")
    years = defaultdict(lambda: defaultdict(dict))
    with f:
        for r in csv.DictReader(f):
            years[int(r["date"][:4])][r["undl_id"]][r["ms_code"]] = r["ms_vote"]
    return years


def lean(years, year, code):
    """% of votes cast the same way as China, minus the same for the US."""
    out = []
    for power in ("CHN", "USA"):
        n = same = 0
        for votes in years.get(year, {}).values():
            a, b = votes.get(code), votes.get(power)
            if a in ("Y", "N", "A") and b in ("Y", "N", "A"):
                n += 1
                same += a == b
        if n < 20:
            return None
        out.append(100 * same / n)
    return out[0] - out[1]


def table(years, panel, span):
    L = {(c, y): lean(years, y, c) for c in panel for y in span}
    med = {}
    for y in span:
        vals = [L[c, y] for c in panel if L[c, y] is not None]
        med[y] = statistics.median(vals) if vals else None
    rel = {k: v - med[k[1]] for k, v in L.items() if v is not None}
    return rel, med


def draft(path):
    years = load(path)
    codes = sorted({c for y in range(2021, 2026) for v in years[y].values() for c in v} - {"USA", "CHN"})
    panel = [c for c in codes if all(lean(years, y, c) is not None for y in range(2021, 2026))]
    rel, med = table(years, panel, range(2007, 2026))
    calls = []
    for c in panel:
        now = rel[c, 2025]
        exp = statistics.mean(rel[c, y] for y in range(2021, 2026))
        if abs(exp - now) >= 2:
            calls.append([c, "toward" if exp > now else "away", round(now, 1), round(exp, 1)])
    hit = n = 0
    by_year = []
    for y in range(2011, 2024):
        h = m = 0
        for c in panel:
            if not all((c, t) in rel for t in range(y - 4, y + 1)) or (c, y + 2) not in rel:
                continue
            p = statistics.mean(rel[c, t] for t in range(y - 4, y + 1)) - rel[c, y]
            a = rel[c, y + 2] - rel[c, y]
            if abs(p) >= 2:
                m += 1
                h += (a >= 1) if p > 0 else (a <= -1)
        hit, n = hit + h, n + m
        by_year.append(100 * h / m)
    world = statistics.mean(med[y] for y in range(2021, 2026))
    record = {
        "issued": "2026-12-25", "target": 2027, "baseline": 2025,
        "source": "UN Digital Library, General Assembly recorded votes, file " + os.path.basename(path).split(".")[0],
        "method": "Lean = % of votes cast the same way as China minus % the same way as the US (yes, no or abstain; absences left out). Each country is compared with the median country that year. Expected 2027 = its 2021-2025 average.",
        "rule": "Right if the 2027 figure differs from the 2025 figure by at least 1 point in the stated direction.",
        "backtest": {"right": hit, "calls": n, "low": round(min(by_year)), "high": round(max(by_year))},
        "world": {"was": round(med[2025], 1), "expected": round(world, 1), "direction": "fall" if world < med[2025] else "rise"},
        "panel": panel, "calls": calls,
    }
    with open("un_calls.json", "w") as f:
        json.dump(record, f, separators=(",", ":"))


def score():
    files = glob.glob("data/*votes_ga*")
    if not files:
        print("No data file in data/. Nothing to score.")
        return
    path = max(files, key=os.path.basename)
    rec = json.load(open("un_calls.json"))
    target = rec["target"]
    stamp = re.match(r"(\d{4})_", os.path.basename(path))
    if not stamp or int(stamp.group(1)) <= target:
        print(f"{path} does not cover all of {target}. Calls stay open.")
        return
    years = load(path)
    if len(years.get(target, {})) < 30:
        sys.exit(f"Only {len(years.get(target, {}))} votes dated {target}; check the file.")
    rel, med = table(years, rec["panel"], [target])
    out = {"source": os.path.basename(path), "countries": {}}
    for code, direction, was, _ in rec["calls"]:
        if (code, target) in rel:
            got = round(rel[code, target], 1)
            change = round(got - was, 1)
            out["countries"][code] = {"actual": got, "right": change >= 1 if direction == "toward" else change <= -1}
    w = rec["world"]
    change = round(med[target] - w["was"], 1)
    out["world"] = {"actual": round(med[target], 1), "right": change <= -1 if w["direction"] == "fall" else change >= 1}
    with open("un_results.json", "w") as f:
        json.dump(out, f, indent=1)
    print(f"Scored {len(out['countries'])} country calls.")


if __name__ == "__main__":
    draft(sys.argv[2]) if sys.argv[1:2] == ["draft"] else score()
