"""원본(.cache/raw)으로 화면용 데이터 파일을 만듭니다. API를 부르지 않습니다.

만드는 파일
  data/gu/<시군구 코드 5자리>.csv  시군구별 거래 (해제 거래 제외)
  data/summary/<시도 코드>.json     시도 첫 화면용 요약 (전체 / 중개 / 직거래)
  data/geo/complexes.csv           좌표 변환용 단지 목록 (scripts/geocode.py 입력)
원본에 있는 시도는 모두 만듭니다. 화면에 보일지는 data/regions.json의 live가 정합니다.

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
COLS = ["contract_date", "dong", "complex", "area_m2", "floor", "built_year", "price_10k", "deal_type", "bulk", "high"]
BULK_MIN = 5  # 같은 날·같은 단지 거래가 이 수 이상이면 대량(일괄) 거래로 봄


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
        return {"kpi": {"count": 0}, "index": [], "dongs": [], "sggs": [], "quarterly": [], "regions": [], "complexes": [], "latest": []}
    for r in rows:
        r["ppy"] = jsround(r["price"] / (r["area"] / 3.3058))
    rows = sorted(rows, key=lambda r: (r["date"], r["_i"]), reverse=True)
    last = datetime.date.fromisoformat(rows[0]["date"])
    back = lambda d: (last - datetime.timedelta(days=d)).isoformat()
    recent_rows = [r for r in rows if r["date"] > back(91)]
    recent = [r["ppy"] for r in recent_rows]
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
        "high_share": jsround(sum(1 for r in recent_rows if r["high"]) / len(recent_rows) * 1000) / 10 if recent_rows else None,
        "high_recent": sum(1 for r in recent_rows if r["high"]),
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
               "area": r["area"], "floor": r["floor"], "built": r["built"], "price": r["price"], "ppy": r["ppy"], "high": r["high"]}
              for r in rows[:300]]
    dg = defaultdict(list)
    for r in rows:
        dg[(r["code"], r["dong"])].append(r)
    dongs = [{"c": c, "d": d, "n": len(v), "ppy": jsround(statistics.median(x["ppy"] for x in v)),
              "hs": jsround(sum(1 for x in v if x["high"]) / len(v) * 1000) / 10} for (c, d), v in sorted(dg.items())]
    sg = defaultdict(list)
    for r in rows:
        sg[r["code"]].append(r)
    sggs = [{"c": c, "n": len(v), "ppy": jsround(statistics.median(x["ppy"] for x in v)),
             "hs": jsround(sum(1 for x in v if x["high"]) / len(v) * 1000) / 10} for c, v in sorted(sg.items())]
    return {"kpi": kpi, "index": same_complex_index(rows), "dongs": dongs, "sggs": sggs, "quarterly": quarterly, "regions": regions, "complexes": complexes, "latest": latest}


def build_summary(allrows, districts, ms, totals, cancelled):
    return {
        "asof": datetime.date.today().isoformat(),
        "start": f"{ms[0][:4]}-{ms[0][4:]}", "end": f"{ms[-1][:4]}-{ms[-1][4:]}",
        "months": [f"{m[:4]}-{m[4:]}" for m in ms],
        "districts": districts,
        "bulk_min": BULK_MIN,
        "counts": {"api_total": totals, "cancelled": cancelled, "kept": len(allrows),
                   "bulk": sum(1 for r in allrows if r["bulk"]), "high": sum(1 for r in allrows if r["high"]),
                   "direct": sum(1 for r in allrows if r["deal_type"] == "직거래")},
        "variants": {
            # 기본 화면은 대량 거래를 뺀 상태
            "all": summarize([dict(r) for r in allrows if not r["bulk"]]),
            "brokered": summarize([dict(r) for r in allrows if not r["bulk"] and r["deal_type"] != "직거래"]),
            "direct": summarize([dict(r) for r in allrows if not r["bulk"] and r["deal_type"] == "직거래"]),
        },
    }


def main():
    with open(os.path.join("data", "regions.json"), encoding="utf-8") as f:
        region_names = {d["code"]: d["name"] for s in json.load(f) for d in s["districts"]}
    by_gu = defaultdict(list)
    names, totals, cancelled, months = {}, defaultdict(int), defaultdict(int), set()
    addr = defaultdict(lambda: defaultdict(int))  # (code, dong, complex) -> jibun -> 건수
    for path in sorted(glob.glob(os.path.join(CACHE, "raw", "*.json"))):
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        cd = doc["lawd_cd"]
        names[cd] = region_names.get(cd, doc["district"])
        months.add(doc["ym"])
        for it in doc["items"]:
            totals[cd[:2]] += 1
            addr[(cd, it.get("umdNm", ""), it.get("aptNm", ""))][it.get("jibun", "")] += 1
            if it.get("cdealType", "").strip():
                cancelled[cd[:2]] += 1
                continue
            r = to_row(it)
            r["district"] = names[cd]
            r["code"] = doc["lawd_cd"]
            by_gu[doc["lawd_cd"]].append(r)
    # 대량 거래: 같은 구·단지·계약일 거래 수가 BULK_MIN 이상
    cnt = defaultdict(int)
    for cd, rows in by_gu.items():
        for r in rows:
            cnt[(cd, r["complex"], r["date"])] += 1
    # 신고가: 2024년 이후 같은 단지·전용면적(1㎡) 중개거래 최고가 경신 (직거래·대량 거래 제외, 이전 거래가 있어야 함)
    for cd, rows in by_gu.items():
        best = {}
        for r in sorted(rows, key=lambda r: (r["date"], r["price"])):
            r["bulk"] = cnt[(cd, r["complex"], r["date"])] >= BULK_MIN
            r["high"] = False
            if r["bulk"] or r["deal_type"] == "직거래":
                continue
            k = (r["complex"], jsround(r["area"]))
            if k in best and r["price"] > best[k]:
                r["high"] = True
            best[k] = max(best.get(k, 0), r["price"])
    os.makedirs(os.path.join(OUT, "gu"), exist_ok=True)
    allrows, districts, i = defaultdict(list), defaultdict(list), 0
    for cd in sorted(by_gu, key=lambda c: names[c]):
        rows = sorted(by_gu[cd], key=lambda r: (r["date"], r["complex"], r["price"]))
        with open(os.path.join(OUT, "gu", f"{cd}.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(COLS)
            for r in rows:
                w.writerow([r["date"], r["dong"], r["complex"], fmt_area(r["area"]), r["floor"], r["built"], r["price"], r["deal_type"],
                            "1" if r["bulk"] else "", "1" if r["high"] else ""])
        districts[cd[:2]].append({"code": cd, "name": names[cd], "rows": len(rows)})
        for r in rows:
            r["_i"] = i
            i += 1
        allrows[cd[:2]] += rows
    # 좌표 변환용 단지 주소 목록 (scripts/geocode.py 입력)
    os.makedirs(os.path.join(OUT, "geo"), exist_ok=True)
    with open(os.path.join(OUT, "geo", "complexes.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["code", "dong", "complex", "jibun", "trades"])
        for k in sorted(addr):
            jb = max(addr[k].items(), key=lambda kv: kv[1])[0]
            w.writerow([*k, jb, sum(addr[k].values())])
    ms = sorted(months)
    os.makedirs(os.path.join(OUT, "summary"), exist_ok=True)
    for sido in sorted(allrows):
        summary = build_summary(allrows[sido], districts[sido], ms, totals[sido], cancelled[sido])
        with open(os.path.join(OUT, "summary", f"{sido}.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, separators=(",", ":"))
        print(sido, json.dumps(summary["counts"], ensure_ascii=False), "districts", len(districts[sido]), flush=True)


if __name__ == "__main__":
    main()
