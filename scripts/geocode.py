"""단지 지번 주소를 좌표(WGS84)로 바꿉니다. 카카오 로컬 API 또는 VWorld.

입력: data/geo/complexes.csv   (code, dong, complex, jibun, trades)
출력: data/geo/complex_coords.csv (code, dong, complex, lon, lat, how)
      how = parcel(지번 주소로 찾음) | search(단지 이름 검색으로 찾음) | fail

이미 좌표가 있는 단지는 건너뛰므로 매월 새 단지만 조회합니다.
키는 환경 변수에서 읽고 출력 파일에는 쓰지 않습니다.
  KAKAO_REST_API_KEY 가 있으면 카카오(해외 IP에서도 동작, GitHub Actions 가능)
  없으면 VWORLD_API_KEY 로 VWorld (VWorld는 해외 IP를 막아 국내에서만 동작)

사용: KAKAO_REST_API_KEY=... python scripts/geocode.py
"""
import csv
import json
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
SRC = os.path.join("data", "geo", "complexes.csv")
OUT = os.path.join("data", "geo", "complex_coords.csv")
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
                sys.exit(f"카카오 API 인증 실패(HTTP {e.code}): 키와 카카오맵 사용 설정을 확인하세요.")
            print("retry", e.code, file=sys.stderr)
        except Exception as e:
            print("retry", redact(str(e))[:100], file=sys.stderr)
        time.sleep(1.5 * (attempt + 1))
    return []


def kakao_parcel(gu, dong, jibun):
    if not jibun:
        return None
    for d in kakao("/v2/local/search/address.json", f"서울특별시 {gu} {dong} {jibun}"):
        x, y = float(d["x"]), float(d["y"])
        if in_seoul(x, y):
            return x, y
    return None


def kakao_search(gu, dong, name):
    for d in kakao("/v2/local/search/keyword.json", f"{gu} {dong} {name}"):
        x, y = float(d["x"]), float(d["y"])
        if in_seoul(x, y) and ("아파트" in d.get("category_name", "") or dong in d.get("address_name", "")):
            return x, y
    return None


def in_seoul(x, y):
    return LON[0] <= x <= LON[1] and LAT[0] <= y <= LAT[1]


def by_parcel(gu, dong, jibun):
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
    return (x, y) if in_seoul(x, y) else None


def by_search(gu, dong, name):
    d = call("https://api.vworld.kr/req/search", {
        "service": "search", "request": "search", "version": "2.0", "crs": "EPSG:4326",
        "size": "5", "page": "1", "type": "place", "query": f"{gu} {dong} {name}"})
    resp = d.get("response", {})
    if resp.get("status") != "OK":
        return None
    for it in resp.get("result", {}).get("items", []):
        x, y = float(it["point"]["x"]), float(it["point"]["y"])
        if in_seoul(x, y):
            return x, y
    return None


def main():
    done = {}
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                done[(r["code"], r["dong"], r["complex"])] = r
    with open(SRC, encoding="utf-8") as f:
        todo = [r for r in csv.DictReader(f) if (r["code"], r["dong"], r["complex"]) not in done
                or done[(r["code"], r["dong"], r["complex"])]["how"] == "fail"]
    parcel, search = (kakao_parcel, kakao_search) if KAKAO else (by_parcel, by_search)
    print("to geocode:", len(todo), "with", "kakao" if KAKAO else "vworld", flush=True)
    for i, r in enumerate(todo, 1):
        gu = GU.get(r["code"], "")
        how, pt = "parcel", parcel(gu, r["dong"], r["jibun"])
        if pt is None:
            how, pt = "search", search(gu, r["dong"], r["complex"])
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
