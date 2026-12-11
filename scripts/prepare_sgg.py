"""시도별 시군구 경계(data/geo/sgg/<시도>.json)를 만듭니다. 행정구역이 바뀌거나 시도를 늘릴 때 실행합니다.

출처: 통계청 2018 행정동 경계 (southkorea/southkorea-maps kostat/2018).
지금 시군구 코드(data/regions.json)에 맞추려고 2018 행정동을 이름으로 지금 시군구에 붙인 뒤 합칩니다.
2018년 뒤에 나뉜 곳(화성시 4개 구, 부천시 3개 구, 인천 중구·동구·서구 개편)은
그 행정동 안에 있는 단지 좌표(data/geo/coords)가 가장 많이 속한 구로 나눕니다.
좌표가 아직 없으면 나뉘기 전 묶음 하나로 둡니다(속성 c가 빈 값).

속성: c = 시군구 코드(묶음이면 ''), cs = 이 도형에 들어가는 코드 목록(좌표 검사용)

사용: pip install shapely
      python scripts/prepare_sgg.py [skorea-submunicipalities-2018-geo.json]
"""
import csv
import glob
import json
import os
import sys
import urllib.request
from collections import Counter, defaultdict

from shapely.geometry import Point, mapping, shape
from shapely.ops import unary_union
from shapely.strtree import STRtree

SRC = "https://raw.githubusercontent.com/southkorea/southkorea-maps/master/kostat/2018/json/skorea-submunicipalities-2018-geo.json"
OUT = os.path.join("data", "geo", "sgg")
# 통계청 시도 코드 -> 행정 시도 코드
SIDO = {"11": "11", "21": "26", "22": "27", "23": "28", "24": "29", "25": "30", "26": "31", "29": "36", "31": "41",
        "32": "51", "33": "43", "34": "44", "35": "52", "36": "46", "37": "47", "38": "48", "39": "50"}
# 2018 시군구 -> 지금 시군구 이름 (이름이 바뀌거나 나뉜 곳). 값이 여럿이면 단지 좌표로 나눔
SPLIT = {("28", "남구"): ["미추홀구"], ("28", "중구"): ["제물포구", "영종구"], ("28", "동구"): ["제물포구"],
         ("28", "서구"): ["서해구", "검단구"], ("41", "부천시"): ["부천시 원미구", "부천시 소사구", "부천시 오정구"],
         ("41", "화성시"): ["화성시 만세구", "화성시 효행구", "화성시 병점구", "화성시 동탄구"]}
MOVED = {("47", "군위군"): "27"}  # 2023년 대구 편입
SIMPLIFY = 0.0004  # 도 단위 (약 40m)


def ring_area(ring):
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1])) / 2


def d3_rings(polygon):
    # d3-geo는 바깥 고리를 시계 방향(평면 넓이 < 0), 구멍을 반시계 방향으로 기대함
    out = []
    for i, ring in enumerate(polygon):
        ring = [[round(x, 5), round(y, 5)] for x, y in ring]
        a = ring_area(ring)
        if (i == 0 and a > 0) or (i > 0 and a < 0):
            ring = ring[::-1]
        out.append(ring)
    return out


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else None
    if src:
        with open(src, encoding="utf-8") as f:
            fc = json.load(f)
    else:
        with urllib.request.urlopen(SRC, timeout=120) as r:
            fc = json.load(r)
    with open(os.path.join("data", "regions.json"), encoding="utf-8") as f:
        regions = json.load(f)
    code_of = {(s["code"], d["name"].replace(" ", "")): d["code"] for s in regions for d in s["districts"]}
    # 2018 시군구 이름: 행정동 코드 앞 5자리 -> 이름 (행정동 파일에는 시군구 이름이 없어 시군구 파일 규칙을 씀)
    if src:
        with open(src.replace("submunicipalities", "municipalities"), encoding="utf-8") as f:
            muni = json.load(f)
    else:
        with urllib.request.urlopen(SRC.replace("submunicipalities", "municipalities"), timeout=120) as r:
            muni = json.load(r)
    muni_name = {f["properties"]["code"]: f["properties"]["name"] for f in muni["features"]}
    # 단지 좌표 (나뉜 곳 판정용)
    pts = []
    for path in glob.glob(os.path.join("data", "geo", "coords", "*.csv")):
        with open(path, encoding="utf-8") as f:
            pts += [(float(r["lon"]), float(r["lat"]), r["code"]) for r in csv.DictReader(f) if r["how"] != "fail" and r["lon"]]
    tree = STRtree([Point(x, y) for x, y, _ in pts]) if pts else None

    parts = defaultdict(list)  # (시도, 코드 또는 묶음) -> 도형 목록
    groups = {}  # 묶음 키 -> 코드 목록
    unmatched = []
    for ft in fc["features"]:
        kc = ft["properties"]["code"]
        ks, name = kc[:2], muni_name.get(kc[:5], "")
        sido = SIDO[ks]
        sido = MOVED.get((sido, name), sido)
        geom = shape(ft["geometry"]).buffer(0)
        targets = SPLIT.get((sido, name), [name])
        codes = [code_of.get((sido, t.replace(" ", ""))) for t in targets]
        if None in codes:
            unmatched.append((kc, name, targets))
            continue
        if len(codes) == 1:
            parts[(sido, codes[0])].append(geom)
            continue
        # 나뉜 곳: 행정동 안 단지 좌표가 가장 많이 속한 코드
        votes = Counter()
        if tree is not None:
            for i in tree.query(geom, predicate="contains"):
                if pts[i][2] in codes:
                    votes[pts[i][2]] += 1
        if votes:
            parts[(sido, votes.most_common(1)[0][0])].append(geom)
        else:
            key = "+".join(sorted(codes))
            groups[key] = sorted(codes)
            parts[(sido, key)].append(geom)
    if unmatched:
        print("unmatched 2018 units:", unmatched[:10], len(unmatched), file=sys.stderr)
    # 좌표가 없어 묶음으로 남은 행정동은, 같은 묶음 코드 중 이웃 도형에 붙임
    for (sido, key), geoms in list(parts.items()):
        if key not in groups:
            continue
        codes = groups[key]
        rest = []
        for g in geoms:
            best = max(((c, sum(1 for h in parts.get((sido, c), []) if h.intersects(g.buffer(0.0005)))) for c in codes), key=lambda t: t[1])
            if best[1]:
                parts[(sido, best[0])].append(g)
            else:
                rest.append(g)
        if rest:
            parts[(sido, key)] = rest
        else:
            del parts[(sido, key)]
    os.makedirs(OUT, exist_ok=True)
    by_sido = defaultdict(list)
    for (sido, key), geoms in sorted(parts.items()):
        g = unary_union(geoms).simplify(SIMPLIFY, preserve_topology=True)
        polys = [g] if g.geom_type == "Polygon" else list(g.geoms)
        polys = [p for p in polys if p.area > 1e-7]
        coords = [d3_rings(mapping(p)["coordinates"]) for p in polys]
        cs = groups.get(key, [key])
        by_sido[sido].append({"type": "Feature", "properties": {"c": "" if key in groups else key, "cs": cs},
                              "geometry": {"type": "MultiPolygon", "coordinates": coords}})
    for sido, feats in by_sido.items():
        path = os.path.join(OUT, f"{sido}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"type": "FeatureCollection", "source": "통계청 2018 행정동 경계(southkorea/southkorea-maps)를 지금 시군구로 합침",
                       "features": feats}, f, ensure_ascii=False, separators=(",", ":"))
        have = {c for ft in feats for c in ft["properties"]["cs"]}
        want = {d["code"] for s in regions if s["code"] == sido for d in s["districts"]}
        print(sido, len(feats), "features", os.path.getsize(path), "bytes", "missing:", sorted(want - have) or "-")


if __name__ == "__main__":
    main()
