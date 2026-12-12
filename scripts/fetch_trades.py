"""아파트 매매 실거래가(국토교통부, 공공데이터포털) 원본 수집.

API가 주는 거래 필드를 모두 시군구·월 단위 JSON으로 저장합니다(.cache/raw).
화면용 파일은 build_data.py가 이 원본으로 만듭니다.
대상 시군구는 data/regions.json에서 읽습니다. 기본은 화면에 켜진(live) 시도 전체.

일일 호출 한도(개발계정 10,000회)를 넘으면 바로 멈추고 종료 코드 3으로 끝납니다.
이미 받은 달은 건너뛰므로 다음 날 같은 명령을 다시 실행하면 이어서 받습니다.

사용: DATA_GO_KR_SERVICE_KEY=... python scripts/fetch_trades.py
선택: SIDO=41,28 (시도 코드, all = 전국)  START_YM=202401 END_YM=202611 CACHE_DIR=.cache THREADS=6
"""
import datetime
import threading
import json
import os
import ssl
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

KEY = os.environ["DATA_GO_KR_SERVICE_KEY"]
URL = "https://apis.data.go.kr/1613000/RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade"
CTX = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE"))
RAW = os.path.join(os.environ.get("CACHE_DIR", ".cache"), "raw")
with open(os.path.join("data", "regions.json"), encoding="utf-8") as _f:
    REGIONS = json.load(_f)
_want = os.environ.get("SIDO", "")
GU = {d["code"]: d["name"] for s in REGIONS
      if (_want == "all" or s["code"] in _want.split(",") if _want else s["live"]) for d in s["districts"]}
STOP = threading.Event()  # 일일 한도 초과


class QuotaExceeded(Exception):
    pass


def months(start, end):
    y, m = int(start[:4]), int(start[4:])
    out = []
    while f"{y}{m:02d}" <= end:
        out.append(f"{y}{m:02d}")
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


_last = datetime.date.today().replace(day=1) - datetime.timedelta(days=1)
START = os.environ.get("START_YM", "202401")
END = os.environ.get("END_YM", f"{_last.year}{_last.month:02d}")
MONTHS = months(START, END)
FRESH = set(MONTHS[-3:])  # 최근 3개월은 신고 지연·해제로 바뀌므로 항상 다시 받음


def get(cd, ym, page):
    if STOP.is_set():
        raise QuotaExceeded()
    q = urllib.parse.urlencode({"serviceKey": KEY, "LAWD_CD": cd, "DEAL_YMD": ym, "numOfRows": "1000", "pageNo": str(page)})
    for attempt in range(8):
        try:
            with urllib.request.urlopen(URL + "?" + q, context=CTX, timeout=60) as r:
                root = ET.fromstring(r.read())
            code = root.findtext(".//resultCode")
            msg = root.findtext(".//resultMsg") or root.findtext(".//returnAuthMsg") or ""
            if code == "22" or "LIMITED_NUMBER" in msg:  # 일일 호출 한도 초과: 재시도하지 않음
                STOP.set()
                raise QuotaExceeded()
            if code not in ("00", "000"):
                raise RuntimeError(f"resultCode {code} {root.findtext('.//resultMsg')}")
            return root
        except QuotaExceeded:
            raise
        except Exception as e:  # 네트워크 끊김, 일시 오류
            print("retry", cd, ym, page, str(e).replace(KEY, "***")[:120], file=sys.stderr)
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"failed {cd} {ym} {page}")


def job(args):
    cd, ym = args
    if STOP.is_set():
        return cd, ym, None
    path = os.path.join(RAW, f"{cd}_{ym}.json")
    if ym not in FRESH and os.path.exists(path):
        return cd, ym, None
    items, page, total = [], 1, 0
    while True:
        root = get(cd, ym, page)
        total = int(root.findtext(".//totalCount") or 0)
        got = root.findall(".//item")
        items += [{c.tag: (c.text or "").strip() for c in it} for it in got]
        if len(items) >= total or not got:
            break
        page += 1
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"lawd_cd": cd, "district": GU[cd], "ym": ym, "total": total, "items": items}, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)
    return cd, ym, len(items)


def main():
    os.makedirs(RAW, exist_ok=True)
    jobs = [(cd, ym) for cd in GU for ym in MONTHS]
    todo = sum(1 for cd, ym in jobs if ym in FRESH or not os.path.exists(os.path.join(RAW, f"{cd}_{ym}.json")))
    print(f"{len(GU)} districts x {len(MONTHS)} months = {len(jobs)} jobs, {todo} to fetch (pages > 1 add calls)", flush=True)

    def safe(a):
        try:
            return job(a)
        except QuotaExceeded:
            return a[0], a[1], None

    with ThreadPoolExecutor(int(os.environ.get("THREADS", "6"))) as ex:
        for i, (cd, ym, n) in enumerate(ex.map(safe, jobs), 1):
            if i % 25 == 0 or i == len(jobs):
                print("progress", i, "/", len(jobs), cd, ym, flush=True)
    left = sum(1 for cd, ym in jobs if not os.path.exists(os.path.join(RAW, f"{cd}_{ym}.json")))
    if STOP.is_set():
        print(f"일일 호출 한도 초과로 멈춤. 남은 작업 {left}개는 내일 다시 실행하면 이어서 받습니다.", flush=True)
        sys.exit(3)
    print("done", len(jobs), "missing", left, flush=True)


if __name__ == "__main__":
    main()
