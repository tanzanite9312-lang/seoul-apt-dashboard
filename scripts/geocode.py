"""단지 지번 주소를 좌표(WGS84)로 바꿉니다. 카카오 로컬 API 또는 VWorld.

입력: data/geo/complexes.csv            (code, dong, complex, jibun, trades)
출력: data/geo/coords/<시도 코드>.csv    (code, dong, complex, lon, lat, how)
      how = parcel(지번 주소로 찾음) | search(단지 이름 검색으로 찾음) | fail
찾은 좌표가 자기 법정동 경계(data/geo/dong/<시도>.json, 있는 시도만) 밖으로 1.5km 넘게 떨어지면
버리고 다음 방법을 쓰며, 끝내 못 찾으면 fail 입니다. 이미 있는 좌표도 매번 다시 검사합니다.

이미 좌표가 있는 단지는 건너뛰므로 매월 새 단지만 조회합니다.
키는 환경 변수에서 읽고 출력 파일에는 쓰지 않습니다.
  KAKAO_REST_API_KEY 가 있으면 카카오(해외 IP에서도 동작, GitHub Actions 가능)
  없으면 VWORLD_API_KEY 로 VWorld (VWorld는 해외 IP를 막아 국내에서만 동작)

사용: KAKAO_REST_API_KEY=... python scripts/geocode.py [입력.csv 출력폴더]
"""
import csv
import glob
import json
import math
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

KAKAO = os.environ.get("KAKAO_REST_API_KEY", "")
KEY = os.environ.get("VWORLD_API_KEY", "")
if not KAKAO and not KEY:
    sys.exit("KAKAO_REST_API_KEY 또는 VWORLD_API_KEY 환경 변수가 필요합니다.")
SECRETS = [k for k in (KAKAO, KEY) if k]
CTX = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE"))
SRC = sys.argv[1] if len(sys.argv) > 2 else os.path.join("data", "geo", "complexes.csv")
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join("data", "geo", "coords")
DONG = os.path.join("data", "geo", "dong", "*.json")
SGG = os.path.join("data", "geo", "sgg", "*.json")  # 법정동 경계가 없는 시도는 시군구 경계로 검사
THREADS = int(os.environ.get("THREADS", "4"))
STOP = threading.Event()
STOP_MSG = []
MAX_KM = 1.5  # 자기 법정동 경계에서 이만큼 넘게 떨어지면 잘못 찾은 것으로 봄
with open(os.path.join("data", "regions.json"), encoding="utf-8") as _f:
    _regions = json.load(_f)
GU = {d["code"]: f'{s["name"]} {d["name"]}' for s in _regions for d in s["districts"]}  # 주소 앞부분 (시도 시군구)
# 대한민국 대략 범위 (잘못 찾은 좌표 거르기)
LON = (124.5, 132.0)
LAT = (33.0, 38.7)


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
            if e.code in (401, 403, 429):
                STOP_MSG.append(f"카카오 API 인증 실패(HTTP {e.code}): REST API 키인지, 카카오맵 사용 설정이 켜져 있는지 확인하세요."
                                if e.code != 429 else "카카오 API 호출 한도를 넘었습니다(HTTP 429). 내일 다시 실행하면 이어서 합니다.")
                STOP.set()
                return []
            print("retry", e.code, file=sys.stderr)
        except Exception as e:
            print("retry", redact(str(e))[:100], file=sys.stderr)
        time.sleep(1.5 * (attempt + 1))
    return []


def kakao_parcel(gu, dong, jibun, ok):
    if not jibun:
        return None
    for d in kakao("/v2/local/search/address.json", f"{gu} {dong} {jibun}"):
        x, y = float(d["x"]), float(d["y"])
        if in_korea(x, y) and ok(x, y):
            return x, y
    return None


def kakao_search(gu, dong, name, ok):
    # 이름 그대로 못 찾으면 괄호 부분('(85블럭)' 등)과 기호를 뺀 이름으로 한 번 더
    plain = re.sub(r"\s+", " ", re.sub(r"[`'’\"]", "", re.sub(r"\(.*?\)", "", name))).strip()
    for nm in dict.fromkeys([name, plain]):
        if nm:
            pt = _kakao_search(gu, dong, nm, ok)
            if pt:
                return pt
    return None


def _kakao_search(gu, dong, name, ok):
    docs = kakao("/v2/local/search/keyword.json", f"{gu.split(' ', 1)[-1]} {dong} {name}")
    # 아파트 분류이면서 같은 동 주소인 것을 먼저, 그다음 둘 중 하나라도 맞는 것
    def rank(d):
        return ("아파트" not in d.get("category_name", "")) + (dong not in d.get("address_name", ""))
    for d in sorted(docs, key=rank):
        if rank(d) > 1:
            continue
        x, y = float(d["x"]), float(d["y"])
        if in_korea(x, y) and ok(x, y):
            return x, y
    return None


def in_korea(x, y):
    return LON[0] <= x <= LON[1] and LAT[0] <= y <= LAT[1]


def by_parcel(gu, dong, jibun, ok):
    if not jibun:
        return None
    d = call("https://api.vworld.kr/req/address", {
        "service": "address", "request": "getcoord", "version": "2.0", "crs": "epsg:4326",
        "type": "parcel", "refine": "true", "simple": "true",
        "address": f"{gu} {dong} {jibun}"})
    resp = d.get("response", {})
    if resp.get("status") != "OK":
        return None
    p = resp["result"]["point"]
    x, y = float(p["x"]), float(p["y"])
    return (x, y) if in_korea(x, y) and ok(x, y) else None


def by_search(gu, dong, name, ok):
    d = call("https://api.vworld.kr/req/search", {
        "service": "search", "request": "search", "version": "2.0", "crs": "EPSG:4326",
        "size": "5", "page": "1", "type": "place", "query": f"{gu.split(' ', 1)[-1]} {dong} {name}"})
    resp = d.get("response", {})
    if resp.get("status") != "OK":
        return None
    for it in resp.get("result", {}).get("items", []):
        x, y = float(it["point"]["x"]), float(it["point"]["y"])
        if in_korea(x, y) and ok(x, y):
            return x, y
    return None


def load_dongs():
    """(구 코드, 동 이름) -> 다각형 고리 목록 (경도, 위도)."""
    out = {}
    feats = []
    for path in sorted(glob.glob(DONG)):
        with open(path, encoding="utf-8") as f:
            feats += json.load(f)["features"]
    for ft in feats:
        g = ft["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        key = (ft["properties"]["c"], ft["properties"]["d"])
        out.setdefault(key, []).extend(ring for poly in polys for ring in poly)
    return out


def load_sggs():
    """시군구 코드 -> 다각형 고리 목록. 나뉜 시의 묶음 도형은 묶음 안 모든 코드에 씀."""
    out = {}
    for path in sorted(glob.glob(SGG)):
        with open(path, encoding="utf-8") as f:
            for ft in json.load(f)["features"]:
                rings = [ring for poly in ft["geometry"]["coordinates"] for ring in poly]
                for c in ft["properties"]["cs"]:
                    out.setdefault(c, []).extend(rings)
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


def checker(dongs, sggs, code, dong):
    """그 단지의 법정동 경계(있으면), 없으면 시군구 경계 기준 검사 함수. 둘 다 없으면 대한민국 범위만 봄."""
    rings = dongs.get((code, dong)) or sggs.get(code)
    return (lambda x, y: True) if not rings else (lambda x, y: km_outside(rings, x, y) <= MAX_KM)


def main():
    done = {}
    for path in sorted(glob.glob(os.path.join(OUT, "*.csv"))):
        with open(path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                done[(r["code"], r["dong"], r["complex"])] = r
    dongs, sggs = load_dongs(), load_sggs()
    # 예전에 찾은 좌표도 동 경계 검사를 다시 해서 멀리 떨어진 것은 다시 조회
    far = 0
    for k, v in done.items():
        if v["how"] != "fail" and not checker(dongs, sggs, k[0], k[1])(float(v["lon"]), float(v["lat"])):
            v.update(lon="", lat="", how="fail")
            far += 1
    if far:
        print("far from own dong, re-checking:", far, flush=True)
    with open(SRC, encoding="utf-8") as f:
        todo = [r for r in csv.DictReader(f) if (r["code"], r["dong"], r["complex"]) not in done
                or done[(r["code"], r["dong"], r["complex"])]["how"] == "fail"]
    parcel, search = (kakao_parcel, kakao_search) if KAKAO else (by_parcel, by_search)
    print("to geocode:", len(todo), "with", "kakao" if KAKAO else "vworld", flush=True)
    lock = threading.Lock()

    def one(r):
        if STOP.is_set():
            return
        gu = GU.get(r["code"], "")
        ok = checker(dongs, sggs, r["code"], r["dong"])
        how, pt = "parcel", parcel(gu, r["dong"], r["jibun"], ok)
        if pt is None and not STOP.is_set():
            how, pt = "search", search(gu, r["dong"], r["complex"], ok)
        if STOP.is_set():
            return  # 한도·인증 문제로 멈춘 단지는 기록하지 않아 다음 실행에 다시 조회
        if pt is None:
            how = "fail"
        with lock:
            done[(r["code"], r["dong"], r["complex"])] = {
                "code": r["code"], "dong": r["dong"], "complex": r["complex"],
                "lon": f"{pt[0]:.6f}" if pt else "", "lat": f"{pt[1]:.6f}" if pt else "", "how": how}
        time.sleep(0.05)

    with ThreadPoolExecutor(THREADS) as ex:
        for i, _ in enumerate(ex.map(one, todo), 1):
            if i % 200 == 0 or i == len(todo):
                with lock:
                    save(done)
                print("progress", i, "/", len(todo), flush=True)
    if STOP.is_set():
        save(done)
        sys.exit(STOP_MSG[0])
    save(done)
    hows = {}
    for v in done.values():
        hows[v["how"]] = hows.get(v["how"], 0) + 1
    print("done", hows, flush=True)


def save(done):
    """시도별 파일로 나눠 씀 (화면은 고른 시도의 파일만 받음)."""
    os.makedirs(OUT, exist_ok=True)
    by_sido = {}
    for v in done.values():
        by_sido.setdefault(v["code"][:2], []).append(v)
    for sido, rows in by_sido.items():
        rows.sort(key=lambda v: (v["code"], v["dong"], v["complex"]))
        path = os.path.join(OUT, f"{sido}.csv")
        with open(path + ".tmp", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["code", "dong", "complex", "lon", "lat", "how"])
            w.writeheader()
            w.writerows(rows)
        os.replace(path + ".tmp", path)


if __name__ == "__main__":
    main()
