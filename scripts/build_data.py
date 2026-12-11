"""원본(.cache/raw)으로 화면용 데이터 파일을 만듭니다. API를 부르지 않습니다.

만드는 파일
  data/gu/<법정동코드 5자리>.csv  구별 거래 (해제 거래 제외)
  data/summary.json                서울 전체 첫 화면용 요약 (전체 / 직거래 제외)

사용: python scripts/build_data.py [CACHE_DIR] [OUT_DIR]
"""
import csv
import datetime
import glob
import json
import math
import os
import statistics
import sys
from collections import defaultdict

CACHE = sys.argv[1] if len(sys.argv) > 1 else ".cache"
OUT = sys.argv[2] if len(sys.argv) > 2 else "data"
COLS = ["contract_date", "dong", "complex", "area_m2", "floor", "built_year", "price_10k", "deal_type"]


def jsround(x):
    return math.floor(x + 0.5)


def to_row(it):
    return {
        "date": f"{int(it['dealYear']):04d}-{int(it['dealMonth']):02d}-{int(it['dealDay']):02d}",
        "dong": it.get("umdNm", ""),
        "complex": it.get("aptNm", ""),
        "area": float(it["excluUseAr"]),
        "floor": int(it["floor"]) if it.get("floor", "").lstrip("-").isdigit() else 0,
        "built": int(it["buildYear"]) if it.get("buildYear", "").isdigit() else 0,
        "price": int(it["dealAmount"].replace(",", "")),
        "deal_type": {"중개거래": "중개", "직거래": "직거래"}.get(it.get("dealingGbn", ""), ""),
    }


def fmt_area(a):
    return ("%.4f" % a).rstrip("0").rstrip(".")


def quarter_of(date):
    return f"{date[:4]} Q{(int(date[5:7]) - 1) // 3 + 1}"


def same_complex_index(rows):
    """같은 구·단지·전용면적(1㎡ 단위) 묶음의 분기 간 3.3㎡당 중위가 변화를
    거래 수 가중 중앙값으로 이어 붙인 지수(첫 분기 = 100). app.js와 같은 계산."""
    groups = defaultdict(lambda: defaultdict(list))
    for r in rows:
        groups[quarter_of(r["date"])][f"{r['district']}|{r['complex']}|{jsround(r['area'])}"].append(r["ppy"])
    med = {q: {k: (statistics.median(v), len(v)) for k, v in g.items()} for q, g in groups.items()}
    qs = sorted(med)
    if not qs:
        return []
    qmed = {q: statistics.median(p for v in groups[q].values() for p in v) for q in qs}
    out, level, base = [], 100.0, None
    for q in qs:
        median_idx = jsround(qmed[q] / qmed[qs[0]] * 1000) / 10
        if base is None:
            out.append({"quarter": q, "index": 100, "median_idx": median_idx, "pairs": None})
            base = q
            continue
        pairs = []
        for k, (mb, nb) in med[q].items():
            if k in med[base]:
                ma, na = med[base][k]
                pairs.append((math.log(mb / ma), min(na, nb)))
        if not pairs:
            out.append({"quarter": q, "index": None, "median_idx": median_idx, "pairs": 0})
            continue
        pairs.sort()
        total, cum, link = sum(w for _, w in pairs), 0, 0.0
        for v, w in pairs:
            cum += w
            if cum * 2 >= total:
                link = v
                break
        level *= math.exp(link)
        out.append({"quarter": q, "index": jsround(level * 10) / 10, "median_idx": median_idx, "pairs": len(pairs)})
        base = q
    return out


def summarize(rows):
    if not rows:
        return {"kpi": {"count": 0}, "index": [], "quarterly": [], "regions": [], "complexes": [], "latest": []}
    for r in rows:
        r["ppy"] = jsround(r["price"] / (r["area"] / 3.3058))
    rows = sorted(rows, key=lambda r: (r["date"], r["_i"]), reverse=True)
    last = datetime.date.fromisoformat(rows[0]["date"])
    back = lambda d: (last - datetime.timedelta(days=d)).isoformat()
    recent = [r["ppy"] for r in rows if r["date"] > back(91)]
    prev = [r["ppy"] for r in rows if back(456) < r["date"] <= back(365)]
    pr = jsround(statistics.median(recent)) if recent else None
    pp = statistics.median(prev) if prev else None
    kpi = {
        "count": len(rows),
        "median_eok": jsround(statistics.median(r["price"] for r in rows) / 100) / 100,
        "median_ppy": jsround(statistics.median(r["ppy"] for r in rows)),
        "max_eok": max(r["price"] for r in rows) / 10000,
        "recent_ppy": pr,
        "yoy_pct": jsround((pr / pp - 1) * 1000) / 10 if pr is not None and pp else None,
    }

    def groups(keyf):
        g = defaultdict(list)
        for r in rows:
            g[keyf(r)].append(r["ppy"])
        return {k: {"median_ppy": jsround(statistics.median(v)), "count": len(v)} for k, v in g.items()}

    q = groups(lambda r: f"{r['date'][:4]} Q{(int(r['date'][5:7]) - 1) // 3 + 1}")
    quarterly = [{"quarter": k, **v} for k, v in sorted(q.items())]
    regions = sorted(({"name": k, **v} for k, v in groups(lambda r: r["district"]).items()), key=lambda d: -d["median_ppy"])
    cx = groups(lambda r: (r["district"], r["complex"]))
    complexes = sorted(({"district": k[0], "complex": k[1], **v} for k, v in cx.items() if v["count"] >= 3),
                       key=lambda d: -d["median_ppy"])[:15]
    latest = [{"date": r["date"], "district": r["district"], "dong": r["dong"], "complex": r["complex"],
               "area": r["area"], "floor": r["floor"], "built": r["built"], "price": r["price"], "ppy": r["ppy"]}
              for r in rows[:300]]
    return {"kpi": kpi, "index": same_complex_index(rows), "quarterly": quarterly, "regions": regions, "complexes": complexes, "latest": latest}


def main():
    by_gu = defaultdict(list)
    names, totals, cancelled, months = {}, 0, 0, set()
    for path in sorted(glob.glob(os.path.join(CACHE, "raw", "*.json"))):
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        names[doc["lawd_cd"]] = doc["district"]
        months.add(doc["ym"])
        for it in doc["items"]:
            totals += 1
            if it.get("cdealType", "").strip():
                cancelled += 1
                continue
            r = to_row(it)
            r["district"] = doc["district"]
            by_gu[doc["lawd_cd"]].append(r)
    os.makedirs(os.path.join(OUT, "gu"), exist_ok=True)
    allrows, districts, i = [], [], 0
    for cd in sorted(by_gu, key=lambda c: names[c]):
        rows = sorted(by_gu[cd], key=lambda r: (r["date"], r["complex"], r["price"]))
        with open(os.path.join(OUT, "gu", f"{cd}.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(COLS)
            for r in rows:
                w.writerow([r["date"], r["dong"], r["complex"], fmt_area(r["area"]), r["floor"], r["built"], r["price"], r["deal_type"]])
        districts.append({"code": cd, "name": names[cd], "rows": len(rows)})
        for r in rows:
            r["_i"] = i
            i += 1
        allrows += rows
    ms = sorted(months)
    summary = {
        "asof": datetime.date.today().isoformat(),
        "start": f"{ms[0][:4]}-{ms[0][4:]}", "end": f"{ms[-1][:4]}-{ms[-1][4:]}",
        "months": [f"{m[:4]}-{m[4:]}" for m in ms],
        "districts": districts,
        "counts": {"api_total": totals, "cancelled": cancelled, "kept": len(allrows),
                   "direct": sum(1 for r in allrows if r["deal_type"] == "직거래")},
        "variants": {
            "all": summarize([dict(r) for r in allrows]),
            "brokered": summarize([dict(r) for r in allrows if r["deal_type"] != "직거래"]),
            "direct": summarize([dict(r) for r in allrows if r["deal_type"] == "직거래"]),
        },
    }
    with open(os.path.join(OUT, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps(summary["counts"], ensure_ascii=False), "districts", len(districts))


if __name__ == "__main__":
    main()
