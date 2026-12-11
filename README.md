# 서울 아파트 매매 실거래가 대시보드

국토교통부 **아파트 매매 실거래가 자료**(공공데이터포털 오픈API)로 만든 정적 대시보드입니다. GitHub Pages에서 그대로 열립니다.

- 범위: 서울특별시 25개 구, 계약이 해제된 거래 제외
- 필터: 구 → 법정동 → 단지, 계약 시작·끝 월, 전용면적·층·건축년도·거래금액 범위
- 필터는 주소(URL)에 저장되어 링크로 공유할 수 있습니다
- 라이트/다크 테마 전환

## 파일

| 경로 | 내용 |
| --- | --- |
| `index.html`, `style.css`, `app.js` | 페이지 (d3 v7) |
| `data/seoul_trades.csv` | 거래 데이터 |
| `data/meta.json` | 기준일과 기간 |
| `scripts/fetch_seoul.py` | 데이터 수집 스크립트 |
| `.github/workflows/refresh-data.yml` | 매월 자동 갱신 (선택) |

## 데이터 다시 받기

```bash
DATA_GO_KR_SERVICE_KEY=발급받은_일반인증키 python scripts/fetch_seoul.py data/seoul_trades.csv
```

기본 기간은 2024년 1월부터 지난달까지입니다(`START_YM`, `END_YM`으로 바꿀 수 있음). 25개 구 × 개월 수만큼 호출하므로 개발계정 일일 한도(10,000건) 안에서 동작합니다.

## 자동 갱신

저장소 Settings → Secrets and variables → Actions에 `DATA_GO_KR_SERVICE_KEY`를 등록하면 매월 4일에 데이터를 다시 받아 커밋합니다. Actions 탭에서 수동 실행도 됩니다. 인증키는 저장소 파일에 넣지 마세요.

## 출처

국토교통부, 아파트 매매 실거래가 자료 (공공데이터포털, https://www.data.go.kr). 이 페이지는 공식 서비스가 아닙니다.
