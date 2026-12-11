"""서울 25개 구 아파트 매매 실거래가(국토교통부, 공공데이터포털) 원본 수집.

API가 주는 거래 필드를 모두 구·월 단위 JSON으로 저장합니다(.cache/raw).
화면용 파일은 build_data.py가 이 원본으로 만듭니다.

사용: DATA_GO_KR_SERVICE_KEY=... python scripts/fetch_seoul.py
선택: START_YM=202401 END_YM=202611 CACHE_DIR=.cache THREADS=6
"""
import datetime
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
GU = {"11110": "종로구", "11140": "중구", "11170": "용산구", "11200": "성동구", "11215": "광진구",
      "11230": "동대문구", "11260": "중랑구", "11290": "성북구", "11305": "강북구", "11320": "도봉구",
      "11350": "노원구", "11380": "은평구", "11410": "서대문구", "11440": "마포구", "11470": "양천구",
      "11500": "강서구", "11530": "구로구", "11545": "금천구", "11560": "영등포구", "11590": "동작구",
      "11620": "관악구", "11650": "서초구", "11680": "강남구", "11710": "송파구", "11740": "강동구"}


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
    q = urllib.parse.urlencode({"serviceKey": KEY, "LAWD_CD": cd, "DEAL_YMD": ym, "numOfRows": "1000", "pageNo": str(page)})
    for attempt in range(8):
        try:
            with urllib.request.urlopen(URL + "?" + q, context=CTX, timeout=60) as r:
                root = ET.fromstring(r.read())
            code = root.findtext(".//resultCode")
            if code not in ("00", "000"):
                raise RuntimeError(f"resultCode {code} {root.findtext('.//resultMsg')}")
            return root
        except Exception as e:  # 네트워크 끊김, 일시 오류
            print("retry", cd, ym, page, str(e).replace(KEY, "***")[:120], file=sys.stderr)
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"failed {cd} {ym} {page}")


def job(args):
    cd, ym = args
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
    with ThreadPoolExecutor(int(os.environ.get("THREADS", "6"))) as ex:
        for i, (cd, ym, n) in enumerate(ex.map(job, jobs), 1):
            if i % 25 == 0 or i == len(jobs):
                print("progress", i, "/", len(jobs), cd, ym, flush=True)
    print("done", len(jobs), flush=True)


if __name__ == "__main__":
    main()
