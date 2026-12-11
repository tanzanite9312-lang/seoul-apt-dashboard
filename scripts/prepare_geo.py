"""서울 법정동 경계(GeoJSON)를 받아 지도용으로 줄입니다. 한 번만 실행하면 됩니다.

출처: 서울 열린데이터광장 '서울시 행정구역 읍면동 위치정보'(JUSO, 2015)를
      GeoJSON으로 옮긴 southkorea/seoul-maps 저장소의 단순화 버전.
결과: data/geo/seoul_dong.json  (속성: c=구 코드 5자리, d=법정동 이름)

사용: python scripts/prepare_geo.py
"""
import json
import os
import urllib.request

SRC = "https://raw.githubusercontent.com/southkorea/seoul-maps/master/juso/2015/json/seoul_neighborhoods_geo_simple.json"
OUT = os.path.join("data", "geo", "seoul_dong.json")


def ring_area(ring):
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1])) / 2


def fix(polygon):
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
    with urllib.request.urlopen(SRC, timeout=60) as r:
        src = json.load(r)
    feats = []
    for f in src["features"]:
        g, p = f["geometry"], f["properties"]
        if g["type"] == "Polygon":
            coords = fix(g["coordinates"])
        else:
            coords = [fix(poly) for poly in g["coordinates"]]
        feats.append({"type": "Feature", "properties": {"c": str(p["EMD_CD"])[:5], "d": p["EMD_KOR_NM"]},
                      "geometry": {"type": g["type"], "coordinates": coords}})
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "source": "서울 열린데이터광장 행정구역 읍면동 위치정보(2015) via southkorea/seoul-maps",
                   "features": feats}, f, ensure_ascii=False, separators=(",", ":"))
    print(len(feats), "features ->", OUT, os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()
