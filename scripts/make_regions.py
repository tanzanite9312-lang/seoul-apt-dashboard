"""전국 시군구 코드 목록(data/regions.json)을 만듭니다. 한 번 만들어 커밋해 두고, 행정구역이 바뀔 때만 다시 실행합니다.

입력: 법정동코드 전체 목록 JSON (PublicDataReader 패키지의 raw/code_bdong.json, 2022-09 기준)
      pip download --no-deps PublicDataReader 후 휠 안의 파일 경로를 넘깁니다.
그 뒤 바뀐 행정구역은 아래 FIX에서 손으로 맞춥니다. 실거래 API는 과거 달도 지금 코드로만 돌려주므로
(옛 코드는 0건) 지금 코드만 씁니다.

사용: python scripts/make_regions.py path/to/code_bdong.json
"""
import json
import math
import os
import sys

SIDO = {"11": ("서울특별시", "서울"), "12": ("전남광주통합특별시", "광주·전남"), "26": ("부산광역시", "부산"), "27": ("대구광역시", "대구"), "28": ("인천광역시", "인천"),
        "29": ("광주광역시", "광주"), "30": ("대전광역시", "대전"), "31": ("울산광역시", "울산"), "36": ("세종특별자치시", "세종"),
        "41": ("경기도", "경기"), "43": ("충청북도", "충북"), "44": ("충청남도", "충남"), "46": ("전라남도", "전남"),
        "47": ("경상북도", "경북"), "48": ("경상남도", "경남"), "50": ("제주특별자치도", "제주"),
        "51": ("강원특별자치도", "강원"), "52": ("전북특별자치도", "전북")}
ORDER = ["11", "41", "28", "26", "27", "12", "30", "31", "36", "51", "43", "44", "52", "47", "48", "50"]
DONG_MAP = {"11"}  # 법정동 경계(data/geo/dong)가 있는 시도
LIVE = {"11", "41", "28"}  # 화면에 보이는 시도. 단계마다 늘림 (1단계: 수도권)


def fix(sgg):
    """2022-09 이후 바뀐 행정구역 (실거래 API로 확인, 2026-12)."""
    for c in [c for c in sgg if c[:2] == "42"]:  # 강원특별자치도 2023-06
        sgg["51" + c[2:]] = sgg.pop(c)
    for c in [c for c in sgg if c[:2] == "45"]:  # 전북특별자치도 2024-01
        sgg["52" + c[2:]] = sgg.pop(c)
    sgg["27720"] = sgg.pop("47720")  # 군위군 대구 편입 2023-07
    sgg.pop("41190", None)  # 부천시 구 재설치 2024-01
    sgg.update({"41192": "부천시 원미구", "41194": "부천시 소사구", "41196": "부천시 오정구"})
    sgg.pop("41590")  # 화성시 구 설치 (API는 전 기간 새 코드)
    sgg.update({"41591": "화성시 만세구", "41593": "화성시 효행구", "41595": "화성시 병점구", "41597": "화성시 동탄구"})
    for c in ("28110", "28140", "28260"):  # 인천 행정체제 개편 2026-07 (API는 전 기간 새 코드)
        sgg.pop(c)
    sgg.update({"28125": "제물포구", "28155": "영종구", "28275": "서해구", "28290": "검단구"})
    sgg["36110"] = "세종시"  # 단층제라 표에 시군구 행이 없음
    # 전남광주통합특별시 2026-07 (광주광역시 29 + 전라남도 46 -> 12). 새 코드는 카카오 주소 검색 b_code로 확인
    new12 = {"29110": "12210", "29140": "12240", "29155": "12270", "29170": "12300", "29200": "12330",
             "46110": "12110", "46130": "12130", "46150": "12150", "46170": "12170", "46230": "12190",
             "46710": "12710", "46720": "12720", "46730": "12730", "46770": "12740", "46780": "12750",
             "46790": "12760", "46800": "12770", "46810": "12780", "46820": "12790", "46830": "12800",
             "46840": "12810", "46860": "12820", "46870": "12830", "46880": "12840", "46890": "12850",
             "46900": "12860", "46910": "12870"}
    for old, new in new12.items():
        sgg[new] = sgg.pop(old)
    assert not [c for c in sgg if c[:2] in ("29", "46")], "광주·전남 옛 코드가 남음"
    return sgg


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        d = json.load(f)
    nan = lambda v: v is None or (isinstance(v, float) and math.isnan(v))
    sgg = {}
    for i in d["시군구코드"]:
        if not nan(d["말소일자"][i]) or not nan(d["읍면동명"][i]) or nan(d["시군구명"][i]):
            continue
        if "출장" in d["시군구명"][i] or d["시군구명"][i].endswith("출"):  # 출장소 가상 코드 (전주시효자출 등)
            continue
        sgg[str(d["시군구코드"][i])] = d["시군구명"][i]
    # 구가 있는 시는 구 코드만 씀 (수원시 41110 대신 41111 장안구 등)
    sgg = {c: n for c, n in sgg.items() if not any(o != c and o[:4] == c[:4] and sgg[o].startswith(n + " ") for o in sgg)}
    sgg = fix(sgg)
    out = []
    for s in ORDER:
        name, short = SIDO[s]
        ds = sorted(((c, n) for c, n in sgg.items() if c[:2] == s), key=lambda x: x[0])
        out.append({"code": s, "name": name, "short": short, "live": s in LIVE, "dong_map": s in DONG_MAP, "districts": [{"code": c, "name": n} for c, n in ds]})
    path = os.path.join("data", "regions.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(sum(len(s["districts"]) for s in out), "districts ->", path)
    for s in out:
        print(s["code"], s["short"], len(s["districts"]))


if __name__ == "__main__":
    main()
