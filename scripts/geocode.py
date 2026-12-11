"""단지 지번 주소를 좌표(WGS84)로 바꿉니다. 카카오 로컬 API 또는 VWorld.

입력: data/geo/complexes.csv   (code, dong, complex, jibun, trades)
출력: data/geo/complex_coords.csv (code, dong, complex, lon, lat, how)
      how = parcel(지번 주소로 찾음) | search(단지 이름 검색으로 찾음) | fail
찾은 좌표가 자기 법정동 경계(data/geo/seoul_dong.json) 밖으로 1.5km 넘게 떨어지면
버리고 다음 방법을 쓰며, 끝내 못 찾으면 fail 입니다. 이미 있는 좌표도 매번 다시 검사합니다.

이미 좌표가 있는 단지는 건너뛰므로 매월 새 단지만 조회합니다.
키는 환경 변수에서 읽고 출력 파일에는 쓰지 않습니다.
  KAKAO_REST_API_KEY 가 있으면 카카오(해외 IP에서도 동작, GitHub Actions 가능)
  없으면 VWORLD_API_KEY 로 VWorld (VWorld는 해외 IP를 막아 국내에서만 동작)

사용: KAKAO_REST_API_KEY=... python scripts/geocode.py [입력.csv 출력.csv]
"""
import csv
import json
import math
import os
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

KAKAO = os.environ.get("KAKAO_REST_API_KEY", "")
KEY = os.environ.get("VWORLD_API_KEY", "")
if not KAKAO and not KEY:
    sys.exit("KAKAO_REST_API_KEY 또는 VWORLD_API_KEY 환경 변수가 필요합니다.")
SECRETS = [k for k in (KAKAO, KEY) if k]
CTX = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE"))
SRC = sys.argv[1] if len(sys.argv) > 2 else os.path.join("data", "geo", "complexes.csv")
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join("data", "geo", "complex_coords.csv")
DONG = os.path.join("data", "geo", "seoul_dong.json")
MAX_KM = 1.5  # 자기 법정동 경계에서 이만큼 넘게 떨어지면 잘못 찾은 것으로 봄
GU = {"11110": "종로구", "11140": "중구", "11170": "용산구", "11200": "성동구", "11215": "광진구",
      "11230": "동대문구", "11260": "중랑구", "11290": "성북구", "11305": "강북구", "11320": "도봉구",
      "11350": "노원구", "11380": "은평구", "11410": "서대문구", "11440": "마포구", "11470": "양천구",
      "11500": "강서구", "11530": "구로구", "11545": "금천구", "11560": "영등포구", "11590": "동작구",
      "11620": "관악구", "11650": "서초구", "11680": "강남구", "11710": "송파구", "11740": "강동구"}
# 서울 대략 범위 (잘못 찾은 좌표 거르기)
LON = (126.76, 127.19)
LAT = (37.41, 37.72)


def call(url, params):
    q = urllib.parse.urlencode({**params, "key": KEY, "format": "json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url + "?" + q, context=CTX, timeout=30) as r:
                return json.load(r)
        except Exception as e:
            print("retry", redact(str(e))[:100], file=sys.stderr)
            time.sleep(1.5 * (attempt + 1))
    return {}


def redact(t):
    for k in SECRETS:
        t = t.replace(k, "***")
    return t


def kakao(path, query):
    q = urllib.parse.urlencode({"query": query, "size": "5"} if "keyword" in path else {"query": query})
    req = urllib.request.Request(f"https://dapi.kakao.com{path}?{q}", headers={"Authorization": f"KakaoAK {KAKAO}"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, context=CTX, timeout=30) as r:
                return json.load(r).get("documents", [])
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                sys.exit(f"카카오 API 인증 실패(HTTP {e.code}): REST API 키인지, 카카오맵 사용 설정이 켜져 있는지 확인하세요.")
            if e.code == 429:
                sys.exit("카카오 API 호출 한도를 넘었습니다(HTTP 429). 내일 다시 실행하면 이어서 합니다.")
            print("retry", e.code, file=sys.stderr)
        except Exception as e:
            print("retry", redact(str(e))[:100], file=sys.stderr)
        time.sleep(1.5 * (attempt + 1))
    return []


def kakao_parcel(gu, dong, jibun, ok):
    if not jibun:
        return None
    for d in kakao("/v2/local/search/address.json", f"서울특별시 {gu} {dong} {jibun}"):
        x, y = float(d["x"]), float(d["y"])
        if in_seoul(x, y) and ok(x, y):
            return x, y
    return None


def kakao_search(gu, dong, name, ok):
    docs = kakao("/v2/local/search/keyword.json", f"{gu} {dong} {name}")
    # 아파트 분류이면서 같은 동 주소인 것을 먼저, 그다음 둘 중 하나라도 맞는 것
    def rank(d):
        return ("아파트" not in d.get("category_name", "")) + (dong not in d.get("address_name", ""))
    for d in sorted(docs, key=rank):
        if rank(d) > 1:
            continue
        x, y = float(d["x"]), float(d["y"])
        if in_seoul(x, y) and ok(x, y):
            return x, y
    return None


def in_seoul(x, y):
    return LON[0] <= x <= LON[1] and LAT[0] <= y <= LAT[1]


def by_parcel(gu, dong, jibun, ok):
    if not jibun:
        return None
    d = call("https://api.vworld.kr/req/address", {
        "service": "address", "request": "getcoord", "version": "2.0", "crs": "epsg:4326",
        "type": "parcel", "refine": "true", "simple": "true",
        "address": f"서울특별시 {gu} {dong} {jibun}"})
    resp = d.get("response", {})
    if resp.get("status") != "OK":
        return None
    p = resp["result"]["point"]
    x, y = float(p["x"]), float(p["y"])
    return (x, y) if in_seoul(x, y) and ok(x, y) else None


def by_search(gu, dong, name, ok):
    d = call("https://api.vworld.kr/req/search", {
        "service": "search", "request": "search", "version": "2.0", "crs": "EPSG:4326",
        "size": "5", "page": "1", "type": "place", "query": f"{gu} {dong} {name}"})
    resp = d.get("response", {})
    if resp.get("status") != "OK":
        return None
    for it in resp.get("result", {}).get("items", []):
        x, y = float(it["point"]["x"]), float(it["point"]["y"])
        if in_seoul(x, y) and ok(x, y):
            return x, y
    return None


def load_dongs():
    """(구 코드, 동 이름) -> 다각형 고리 목록 (경도, 위도)."""
    with open(DONG, encoding="utf-8") as f:
        fc = json.load(f)
    out = {}
    for ft in fc["features"]:
        g = ft["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        key = (ft["properties"]["c"], ft["properties"]["d"])
        out.setdefault(key, []).extend(ring for poly in polys for ring in poly)
    return out


def km_outside(rings, x, y):
    """점이 경계 안이면 0, 밖이면 가장 가까운 경계선까지 거리(km). 짧은 거리라 평면 근사."""
    kx, ky = 111.32 * math.cos(math.radians(y)), 110.57
    inside, best = False, float("inf")
    for ring in rings:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                inside = not inside
            ax, ay, bx, by = (x1 - x) * kx, (y1 - y) * ky, (x2 - x) * kx, (y2 - y) * ky
            dx, dy = bx - ax, by - ay
            t = max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy or 1)))
            best = min(best, math.hypot(ax + t * dx, ay + t * dy))
    return 0.0 if inside else best


def checker(dongs, code, dong):
    """그 단지의 동 경계 기준 검사 함수. 경계가 없는 동(구 경계 신고 등)은 서울 범위만 봄."""
    rings = dongs.get((code, dong))
    return (lambda x, y: True) if not rings else (lambda x, y: km_outside(rings, x, y) <= MAX_KM)


def main():
    done = {}
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                done[(r["code"], r["dong"], r["complex"])] = r
    dongs = load_dongs()
    # 예전에 찾은 좌표도 동 경계 검사를 다시 해서 멀리 떨어진 것은 다시 조회
    far = 0
    for k, v in done.items():
        if v["how"] != "fail" and not checker(dongs, k[0], k[1])(float(v["lon"]), float(v["lat"])):
            v.update(lon="", lat="", how="fail")
            far += 1
    if far:
        print("far from own dong, re-checking:", far, flush=True)
    with open(SRC, encoding="utf-8") as f:
        todo = [r for r in csv.DictReader(f) if (r["code"], r["dong"], r["complex"]) not in done
                or done[(r["code"], r["dong"], r["complex"])]["how"] == "fail"]
    parcel, search = (kakao_parcel, kakao_search) if KAKAO else (by_parcel, by_search)
    print("to geocode:", len(todo), "with", "kakao" if KAKAO else "vworld", flush=True)
    for i, r in enumerate(todo, 1):
        gu = GU.get(r["code"], "")
        ok = checker(dongs, r["code"], r["dong"])
        how, pt = "parcel", parcel(gu, r["dong"], r["jibun"], ok)
        if pt is None:
            how, pt = "search", search(gu, r["dong"], r["complex"], ok)
        if pt is None:
            how = "fail"
        done[(r["code"], r["dong"], r["complex"])] = {
            "code": r["code"], "dong": r["dong"], "complex": r["complex"],
            "lon": f"{pt[0]:.6f}" if pt else "", "lat": f"{pt[1]:.6f}" if pt else "", "how": how}
        if i % 200 == 0 or i == len(todo):
            save(done)
            print("progress", i, "/", len(todo), flush=True)
        time.sleep(0.05)
    save(done)
    hows = {}
    for v in done.values():
        hows[v["how"]] = hows.get(v["how"], 0) + 1
    print("done", hows, flush=True)


def save(done):
    rows = sorted(done.values(), key=lambda v: (v["code"], v["dong"], v["complex"]))
    with open(OUT + ".tmp", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["code", "dong", "complex", "lon", "lat", "how"])
        w.writeheader()
        w.writerows(rows)
    os.replace(OUT + ".tmp", OUT)


if __name__ == "__main__":
    main()
