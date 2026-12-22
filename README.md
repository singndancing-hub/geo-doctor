# GEO 닥터 — 주간 1답변 역전 작전실 (AI 입소문 처방전)

> 「GenRank.com 개발·영상 공모전 2027」 개발 트랙 (참가번호 0227) · **v4 보강 제출 (2026-12-22)** · `appVersion 2026-12-22.3`
> 측정 주 **2026-52 (2026-12-20)** · 방법론 **v7.2** · 데이터 **출처: GenRank.com**

**라이브 배포 → [https://web-production-114459f0.up.railway.app](https://web-production-114459f0.up.railway.app)** (로그인 없이 바로 사용 · Railway `GENRANK_API_KEY` 주입 → **실데이터 live 모드**)
**저장소 → [https://github.com/singndancing-hub/geo-doctor](https://github.com/singndancing-hub/geo-doctor)**

손님이 ChatGPT·네이버 AI 브리핑·네이버 AI탭·Claude·Gemini·구글 AI 개요에 “서초 치과 추천해 줘”라고 물었을 때, 왜 경쟁 병원만 나오고 우리 브랜드는 안 나오는지 —
**AI 6곳 중 가장 적은 노력(답변 1개)으로 순위를 뒤집는 1곳(AI × 인용 채널)을 계산해, 이번 주 어디에 어떤 문단·FAQ를 쓸지 실행 브리프로 만들어 주는 웹 서비스**입니다.

## ⚡ 30초 요약 — 무엇인지 · 실행 방법 · 호출 API 경로 · 페이지별 주소

- **무엇인지**: AI 6곳 중 “답변 1개로 순위가 뒤집히는 1곳”을 계산해 이번 주 문단 3줄 + FAQ 3문항 + 확인 일정(.ics)을 만들어 주는 **주간 1답변 역전 작전실**(`/battle/{region}/{category}/{brand}`).
- **실행 방법**: `pip install -r requirements.txt` → `python3 app.py` (http://127.0.0.1:5000) · 운영 `gunicorn -w 2 -b 0.0.0.0:8000 app:app` · 실데이터 `GENRANK_API_KEY=... python3 app.py`. 키가 없으면 2026-52 실측 스냅샷 데모 모드로 100% 동작.
- **실제 호출하는 GenRank.com API v2 경로** (Base `https://www.genrank.com/api/v2`, 서버 전용 `Authorization: Bearer $GENRANK_API_KEY`):
  `GET /models?scope=regional` · `GET /regions` · `GET /categories/{key}` · `GET /categories/{key}/questions?region_id={uuid}` · `GET /questions/{slug}/results?region_id={uuid}&week=` · `GET /questions/{slug}/history?region_id={uuid}&weeks=5[&entity=]` · `GET /entities/search?q=&region_id={uuid}` · `GET /entities/{id}/overview?region_id={uuid}` · `GET /categories/{key}/citations?limit=50&urls=0` · `GET /categories/{key}/matrix?limit=10` · `GET /methodology`
- **브랜드별 고유 주소**: `/diagnose/{region}/{category}/{brand}` · `/prescription/…` · `/battle/…` · `/share/…` (예: `/battle/seoul-seocho/services-health-dental/81do-dental`, `/battle/seoul-gangnam/services-health-dermatology/bls`, `/battle/seoul-mapo/places-cafes/copea`) + `/battle/….md` · `/calendar/….ics` · `/share-card/….png` · `/api/battle/…` — 모두 `sitemap.xml`에 등재
- **페이지별 메타**: 페이지마다 `<title>`·`<meta name=description>`이 그 브랜드·그 화면의 값이고, `og:image`는 홈 `/og-image.png` · 진단·처방전·작전서·공유는 브랜드 공유 카드 `/share-card/{region}/{category}/{brand}.png`(1200×630). `canonical`·`twitter:card=summary_large_image`·JSON-LD 모든 페이지. 실제 태그 예시는 아래 “확인되지 않음 항목 해소 — 증빙 표”와 `docs/V4_EVIDENCE.md`.
- **빈 결과·느린 응답·API 오류**: 빈 응답/인용→`.empty-box` “빈 결과 — 이번 주 응답이 아직 수집되지 않았습니다” / 느린 응답→버튼 “AI 6곳 응답 분석 중… (실데이터 최대 15초)”+`aria-busy`+정적 안내 / 요청 20초 초과(요청당 타임아웃)·API 오류→마지막 저장본 자동 전환+상단 배너 (`geo_doctor/live.py`, `app.py _resolve`).
- **검증**: 단위 테스트 70건 OK · `scripts/verify.py` 100항목 PASS · Playwright 15화면 콘솔에러 0·가로 오버플로 0·상호작용 7종 통과.

---

## 🧭 v4 핵심 — “주간 1답변 역전 작전실(Battle Plan)”

기존의 “브랜드 언급률·순위 진단 리포트” 프레임을 버리고, **이번 주에 딱 1곳만 뒤집는 작전서**로 재포지셔닝했습니다. 모든 숫자는 GenRank.com API v2 실데이터(`geo_doctor/live.py` → `geo_doctor/derive.py` → `geo_doctor/battle.py`)에서 매 요청마다 계산하며 하드코딩 값이 없습니다.

### 1) 역전 타깃 — “가장 적은 노력으로 뒤집는 1곳” (`battle.target`)

선정 기준: **① 뒤집는 데 필요한 답변 수 최소 → ② 역전 효율(가중치 × 언급 결손 × 해당 AI 인용 중 채널 점유율) 최고 → ③ 가중치 최고**.

> 아래 표는 2026-52 공개 페이지 실측을 정규화한 **데모 스냅샷 기준**입니다. 라이브 API(live) 모드는 같은 공식으로 API 실응답에서 계산하며, ① 상위 4~9위 점수가 API에 공개되지 않으면 순위 추정(12위→10위 같은 계단)을 생략하고, ② 인용 도메인 유형이 카테고리 인용 목록에 없는 도메인은 API 라벨대로 `기타`로 표시합니다(예: 라이브 `/api/battle/...` 서초 치과 = `ChatGPT × 기타`, 발견 2는 10답변 동률 #1 vs #2로 `8.5점`).

| 예시 (2026-52 실측) | 뒤집을 1곳 | 효율 | 필요 답변 | 1답변 후 예상 | 판정 |
|---|---|---:|---:|---|---|
| 서초구 치과 81도치과교정과치과의원 (#12 · 10.3점 → 10위 10.7점, 0.4점 차) | **ChatGPT × 자사 홈페이지** (상위 도메인 jsdent.quv.kr 外) | 18.0 | 1답변 | 11.5점 | **10위 역전 ✓** (12위→10위) |
| 강남구 피부과 BLS의원 본점 (#11 · 7.9점 → 10위 8.0점, 0.1점 차) | **AI 브리핑 × 포털** (blog.naver.com) | 16.5 | 1답변 | 10.6점 (+2.7) | **10위 역전 ✓** (11위→5위) |
| 마포구 카페 코페아 신드롬 (#11 · 9.3점 → 10위 9.8점, 0.5점 차) | **AI 브리핑 × 포털** (blog.naver.com ×8) | 16.5 | 1답변 | 14.2점 (+4.9) | **10위 역전 ✓** (11위→5위) |

- 서초 치과는 6개 AI 중 **어디서든 1답변(0.7~2.1점)**이면 0.4점 차를 넘어 10위로 역전합니다(`battle.flipsWithOneAnswer = 6/6`). 그중 효율이 가장 높은 1곳이 ChatGPT × 자사 홈페이지(인용 3/3건 = 100%가 공식 홈페이지)입니다.
- 새 API: `GET /api/battle/{region}/{category}/{brand}[?surface=&extra=]` → `battle` · `disagreement` · `discoveries` · `brief` JSON.

### 2) 원클릭 주간 실행 브리프 — 이번 주에 “어디에, 무엇을” (`brief`)

역전 타깃에서 바로 생성되는 실행물입니다(전부 실측 수치 + `[ ]`만 사장님이 채우는 초안).

1. **어디에** — 해당 AI가 이번 주 인용한 채널 유형·상위 도메인 (예: 자사 홈페이지 · `jsdent.quv.kr(×1), seocholdent.com(×1), topimplant.co.kr(×1)` / AI 브리핑은 `지역 전문 사이트 · dentstat.com(×5)`)
2. **무엇을** — 붙여 넣을 **문단 3줄 초안** + **FAQ 3문항 초안** (실제 질문 문장은 `question.text` 예: “서초 치과 추천해 줘”, 4주 언급·순위·격차는 실측값)
3. **언제 확인** — 다음 측정 주 월요일 09:00 KST (예: `12월 28일 (월) 09:00 KST`) · 캘린더 `.ics` 파일(`/calendar/{region}/{category}/{brand}.ics`)

- **첫 화면(홈)**: 6개 AI 칩(가중치·4주 언급)과 1/2/3답변을 누르면 예상 점수·역전 판정과 함께 **브리프의 채널·도메인·예상 점수·복사 텍스트가 즉시** 바뀝니다(`static/js/app.js` `initBrief`).
- **복사·내려받기**: `주간 브리프 복사` · `FAQ 초안만 복사`(클립보드) · **`GET /battle/{region}/{category}/{brand}.md`**(`text/markdown`, 메모·노션용) · 인쇄/PDF(`?print=1`).
- **작전서 전용 페이지**: `GET /battle/{region}/{category}/{brand}` — 6개 AI를 링크 칩으로 바꿔 비교(`?surface=&extra=`), AI별 1답변 레버리지, `.ics`, GenRank.com 원본 링크.

### 3) AI 6곳 불일치 인덱스 (`disagreement`)

**불일치 지수 = (이번 주 6개 AI 중 단 1곳에서만 불린 브랜드 수) ÷ (6개 AI가 부른 전체 브랜드 수) × 100** · AI별 “이 AI 추천 중 몇 %가 전체 10위권 밖인지”.

- 서초구 치과: 6개 AI가 부른 **32곳 중 28곳(88%)이 단 1개 AI에서만** · 3곳 이상 합의는 3곳뿐 · 1개 AI만 믿으면 그 AI 추천의 **평균 61.5%가 전체 10위권 밖** (가장 제멋대로인 AI: Gemini — 부른 4곳 중 75%가 10위권 밖, 가장 일치: AI 브리핑 75% 일치) · 우리 브랜드 이번 주 0/6곳.
- 강남 피부과 89% (37곳 중 33곳) · 마포 카페 95% (37곳 중 35곳) — 6개 AI가 서로 거의 다른 브랜드를 부른다는 뜻이고, 그래서 “AI 1곳을 골라 뒤집는” 전략이 유효합니다.

### 4) 데이터에서 바로 찾은 놀라운 발견 3가지 (`discoveries` — 전부 실측 계산)

| # | 발견 | 서초 치과 실측 | 계산 근거 |
|---|---|---|---|
| 1 | **사각지대 브랜드** — 상위 10곳 중 AI 1곳 이하에서만 불리는 브랜드 | 상위 10곳 중 **7곳**이 1곳 이하 (#4 반포이치과의원=Claude 1곳, #9·#10은 이번 주 6곳 모두 0곳인데도 4주 점수로 10위권 유지) | 이번 주 6개 AI 응답 `entities` × 지역 10위권 교차 (`GET /questions/{slug}/results`) |
| 2 | **같은 언급 수, 다른 점수** — 언급 횟수보다 어느 AI 가중치에서 불렸는지 | **#4 반포이(5답변·19.8점) vs #10 하루플란트(5답변·10.7점) = 9.1점 차** · 우리(4답변·10.3점)는 같은 4답변인 #9 가야치과병원(12.6점)보다 2.3점 낮음 | 10위권 `mentions4w` 그룹핑 × `score` (`GET /entities/{id}/overview`) · 가중치 1위 AI 브리핑 33% vs 최하위 AI 탭 11% = 3.0배 |
| 3 | **1답변 레버리지** — 같은 1답변인데 AI별 점수·순위 상승이 3배 차 | AI 브리핑 1답변 **+2.1점 (#12→#10, 2계단)** vs AI 탭 1답변 **+0.7점 (×3.0)** · 격차 0.4점은 가장 약한 AI의 1답변(0.7점)보다 작아 **6/6곳 어디서든 1답변으로 역전** | 1답변 가치 2.14점(=10위 10.7점 ÷ 10위 5답변) × AI 가중치 ÷ 최대 가중치 · 1순위 통로 ChatGPT × 자사 홈페이지(인용 3/3건, 상위 도메인 jsdent.quv.kr ×1) |

### 5) 디자인과 만듦새 — v4 “작전 브리핑” 에디토리얼 시스템

- **그라데이션 0건 · 왼쪽 색 띠 장식 0건 · 균일한 그림자 카드 격자 최소화** (`static/css/app.css` v4 레이어, `grep gradient` 0).
- 색은 4개만: 종이 `#F3F0E7` · 잉크 `#14201D` · 솔잎 `#0E5B54` · 신호 `#C2410C`. 강조는 신호색 1곳(“1곳”, 역전 판정, 불일치 지수)에만.
- 모노 라벨(`NO. 2026-52-SEOCHO-172 · 주간 1답변 역전 작전서`, `DISCOVERIES`, `LEVERAGE`) + 괘선(border) + 굵은 제목 + 큰 숫자(tabular-nums)로 “현장 작전서” 서식을 만들었습니다. 첫 화면 `.battle-slip`은 1.5px 잉크 테두리 + 오프셋 종이 그림자(8px 8px 0 #E3DAC4).
- 홈은 **① 리드 → ② 작전 슬립(좌: 시뮬레이터 / 우: 원클릭 브리프) → ③ 내 브랜드 폼 → ④ 불일치 인덱스 · 발견 3 → ⑤ 작동 순서** 순서. 모바일 390×844에서 1열로 자연스럽게 쌓이고 가로 오버플로 0.
- 실측 캡처(로컬 390×844 · 1440×900, Playwright Chromium): `screenshots/01_home_mobile_390x844.png` · `07_home_desktop_1440x900.png` · `17_battle_mobile_390x844.png` · `18_battle_desktop_1440x900.png` · `08_dashboard_desktop_1440x900.png` · `09_prescription_desktop_1440x900.png` 및 라이브 캡처 `docs/screenshots/live-*.png`.

### 6) v4.1 보정 — 첫 재제출 피드백에서 확인된 회귀 바로잡기

- **홈 첫 화면의 GenRank.com 원본 링크 회복**: 작전 슬립 수치 바로 아래·신뢰 지표·푸터에 그 데이터의 **질문 원본 / 브랜드 페이지(/ko-kr/e/…-seoul-seocho) / 지역×업종 결과(/ko-kr/c/…/r/seoul-seocho) / 인용 출처** 링크를 구체 URL로 다시 배치했고, 푸터에 **브랜드별 주소(작전서·진단) 목록**을 추가했습니다(3개 지역×업종 6개 링크).
- **실행 브리프에서 `[ ]` 빈칸 제거**: 문단 3줄·FAQ 3문항을 **그대로 붙여 넣어도 되는 완성 문장**으로 생성합니다(예: “81도치과교정과치과의원은 서울 서초구에서 치과를 운영하는 곳입니다.” “방문 전 치과 항목·위치·예약 방법은 jsdent.quv.kr에서 확인하세요.”). “내용 없는 빈 칸”으로 보이던 대괄호 자리표시자를 없앴습니다.
- **실행 방법·호출 API 경로를 README 최상단 ‘30초 요약’으로**: 무엇인지·`pip install … && python3 app.py`·호출하는 GenRank.com API v2 11개 경로·브랜드별 주소·페이지별 메타·빈 결과/느린 응답 처리를 첫 60줄 안에 요약했습니다.
- **빈 결과·느린 응답·API 오류를 각각 명시**: 빈 응답/인용 → `.empty-box` “빈 결과 — 이번 주 응답이 아직 수집되지 않았습니다” (불일치 카드·출처 목록) / 느린 응답 → 버튼 “AI 6곳 응답 분석 중… (실데이터 최대 15초)” + `aria-busy` + 첫 화면 정적 안내 `.slow-note` / 요청 20초 초과·API 오류 → 마지막 저장본 자동 전환 + 상단 배너.
- **첫 화면 바로 쓰기**: 리드 문구를 한 줄 줄이고 첫 화면에 **‘내 브랜드로 바로 받기 ↓’** 버튼을 추가했습니다.

### 7) “확인되지 않음” 항목 해소 — 증빙 표

| 이전 평가에서 확인되지 않았다는 항목 | v4 증빙 (코드·주소·실측) |
|---|---|
| 페이지마다 제목·설명·공유 그림(og:image)을 단다 | 템플릿마다 `{% block title %}` + 최상단 `{% set og_desc = … %}` (진단·처방전·작전서·공유는 브랜드별 설명). **`og:image`는 홈만 `/og-image.png`, 진단·처방전·작전서·공유는 그 브랜드의 공유 카드 PNG `/share-card/{region}/{category}/{brand}.png`(1200×630)**. 5개 페이지 제목·설명 서로 다름(`scripts/verify.py` `seo.page_specific_meta` 실제 HTML 검사). 예: `<meta property="og:image" content="https://web-production-114459f0.up.railway.app/share-card/seoul-seocho/services-health-dental/81do-dental.png">` |
| 브랜드·카테고리·질문마다 따로 열리는 주소를 만든다 | 브랜드별 고유 주소 4종: `/diagnose/{region}/{category}/{brand}` · `/prescription/…` · `/battle/…` · `/share/…` (+ `/share-card/….png` · `/battle/….md` · `/calendar/….ics`). 예: 서초 치과 81도치과 `/battle/seoul-seocho/services-health-dental/81do-dental`, 강남 피부과 BLS `/battle/seoul-gangnam/services-health-dermatology/bls`, 마포 카페 코페아 `/battle/seoul-mapo/places-cafes/copea`. `sitemap.xml`에 전부 등재, 제목·설명·og:image 모두 그 브랜드 값. |
| 달력 저장(.ics)이 설명에만 있고 코드에서 확인되지 않음 | **`app.py` `calendar_ics()` — `GET /calendar/{region}/{category}/{brand}.ics`** → `text/calendar`, `BEGIN:VEVENT`, `DTSTART:20261228T000000Z`(다음 주 월요일 09:00 KST), `TRIGGER:-PT30M`, 체크리스트·처방전 URL·`출처: GenRank.com`. 화면 노출: 처방전 ‘다음 주 월요일 9시 리마인드 캘린더(.ics) 저장’ 버튼 + 작전서 페이지 ‘다음 주 월요일 9시 알림(.ics)’ 버튼. `scripts/verify.py` `feature.calendar_ics`가 응답 본문까지 검사. |
| 응답을 저장해 두고 새 측정 주가 나오면 다시 읽어 갱신 | `geo_doctor/genrank_client.py` — ETag(`If-None-Match`) + 304 재검증, 300초 메모리 캐시, 429 `Retry-After` 지수 백오프. 스냅샷은 측정 주(`week_start`)별 정적 폴백(`data/snapshots/ko/2026-52/`) + 매주 월요일 09:00 KST `.ics` 알림으로 다음 측정 주 확인. `scripts/fetch_snapshots.py`가 새 주 스냅샷을 받아 교체. |
| GenRank.com API 실제 호출 예시 | 아래 “실제 호출 예시” 절 — 서버가 부르는 v2 경로·쿼리·정규화 스키마와 라이브 `/api/battle` 응답 발췌. |
| 데이터의 새 쓰임 — 근거와 함께 보여 주는 발견 | 위 표의 발견 3가지(모두 실측 수치 + 계산식 + API 경로 표기)와 AI 불일치 인덱스. `/api/battle/…` JSON으로 그대로 확인 가능. |

### 실제 호출 예시 (서버 측 전용 · 키는 환경변수)

```bash
# geo_doctor/live.py build_snapshot_from_api() 가 서버에서 실행하는 호출 (Authorization 헤더는 서버 메모리에서만)
curl -s -H "Authorization: Bearer $GENRANK_API_KEY" \
  "https://www.genrank.com/api/v2/questions/services-health-dental--seoul-seocho/results?region_id=<region_uuid>&language=ko"

# 이 서비스의 검증된 출력 (라이브)
curl -s "https://web-production-114459f0.up.railway.app/api/battle/seoul-seocho/services-health-dental/81do-dental?surface=naver-ai-briefing"
```

응답 정규화 스키마(`GET /questions/{slug}/results`): `week_start` · `methodology_version` · `models[{model_id,name,weight}]` · `responses[{model_id,status,entities[{id,name,rank}],citations[{url,domain,title,type}]}]` · `cells_4w{cells[{entity_id,model_id,mentions,trials}]}`. 이 값에서 ① 4주 언급률·10위 격차 ② 누락 AI ③ 인용 채널 유형·상위 도메인 ④ AI별 1답변 레버리지 ⑤ 역전 타깃·불일치 인덱스·발견 3가지·실행 브리프를 계산합니다. `GET /api/battle/...` 응답 예(서초 치과 81도치과, 2026-12-22 실측): `battle.target = {surfaceShort:"ChatGPT", channelLabel:"자사 홈페이지", efficiencyScore:18.0, answersNeeded:1, projected1:11.5, beatsAt1:true}`, `disagreement.disagreementPct = 88`, `discoveries = ["7/10", "9.1점", "×3.0"]`.

---

## ⚡ 빠른 실행 (Quick start)

```bash
# 1) 의존성 설치 (Python 3.12+, Flask 3.1 · Pillow · requests · gunicorn)
pip install -r requirements.txt

# 2) 실행 — 키가 없으면 2026-52 실측 스냅샷 기반 데모 모드로 100% 동작
python3 app.py                              # → http://127.0.0.1:5000
#    실데이터 모드(선택): GENRANK_API_KEY=... python3 app.py
#    운영 서버: gunicorn -w 2 -b 0.0.0.0:8000 app:app

# 3) 검증
python3 -m unittest discover -s tests -v    # 단위 테스트 70건
python3 scripts/verify.py http://127.0.0.1:5000   # HTTP·보안·SEO·브리프·단위 테스트 100항목 → verify_report.json
```

Docker: `docker build -t geo-doctor . && docker run -p 8000:8000 -e GENRANK_API_KEY=... geo-doctor` · 헬스체크: `GET /api/health` (`mode: "live"|"demo"`, `appVersion: "2026-12-22.3"`).

---

## 🎯 왜 기존 순위 대시보드와 다른가 — 핵심은 ‘역전 처방’

GenRank.com 화면은 “지금 몇 위인지”를 보여 줍니다. GEO 닥터는 같은 API v2 데이터를 **다음 주 행동**으로 바꿉니다.

| 구분 | 기존 순위 대시보드 | GEO 닥터 (AI 입소문 처방전) |
|---|---|---|
| 보여 주는 것 | 현재 순위·점수·언급 횟수 | **① 10위 격차(점수·언급 답변 수) ② 이번 주 누락된 AI 패널 ③ 인용 출처 유형 점유율과 상위 도메인 ④ 급상승 경쟁사 ⑤ 4주 추이** |
| 핵심 기능 | 정적 표 | **AI 순위 역전 처방 시뮬레이터** — 공략 AI(6곳) × 추가 답변(1·2·3) × AI 가중치 × (1−우리 언급률) × 해당 AI 인용 채널 점유율로 **역전 효율·예상 점수·10위 역전 여부**를 즉시 계산 (홈 첫 화면·진단 결과·처방전에 탑재) |
| 결과물 | 화면에서 끝 | **처방전 1장**: 다음 주 체크리스트 최대 5개(localStorage 저장) · **처방전·체크리스트 텍스트 복사 버튼** · 공유 카드 PNG(1200×630/1080×1080) · 인쇄/PDF |
| GenRank.com 연결 | 없음 | 모든 진단·처방전·공유 화면과 데이터 출처 표에서 **GenRank.com 질문 / 지역·카테고리 / 브랜드(엔티티) / 인용 출처 원본 페이지로 바로 이동** |
| 다시 찾을 이유 | 없음 | 매주 월요일 새 측정 주 반영 · 최근 본 진단(localStorage) · 체크리스트 진행 저장 · 공유 카드로 팀 공유 |

실제 사용 시나리오: 서울 서초구 치과 원장이 월요일 오전 10분 —
① 홈에서 서초구·치과·81도치과 선택 → ② 진단에서 `#12 · 10.3점 → 10위 하루플란트 10.7점 (0.4점·1답변 차)` 확인 → ③ 시뮬레이터에서 네이버 AI 브리핑 1답변 → `12.4점 · 10위 역전 예상 ✓` → ④ 처방전에서 “ChatGPT × 자사 홈페이지(효율 18.0)” 1순위, 다음 주 체크리스트 5개 확인·복사 → ⑤ 공유 카드 저장 후 카톡으로 팀에 공유.

---

## 🔌 실제 호출하는 GenRank.com API v2 엔드포인트

모든 호출은 **서버(Flask)에서만** `Authorization: Bearer $GENRANK_API_KEY`로 일어나며 브라우저로 키를 보내지 않습니다(`geo_doctor/live.py`·`geo_doctor/genrank_client.py`). 응답은 ETag 재검증 + 메모리 캐시(300초), 429 `RATE_LIMITED`는 `Retry-After` 지수 백오프로 재시도합니다.

| 용도 | 실제 호출 경로 (Base: `https://www.genrank.com/api/v2`) | 쓰는 화면 |
|---|---|---|
| AI 패널 6곳·지역 가중치 | `GET /models?scope=regional` | 6 AI 언급 지도·시뮬레이터 가중치 |
| 지역 목록·게시 게이트(UUID) | `GET /regions` | 진단 조건·지역 미게시 예외 상태 |
| 카테고리 상세 | `GET /categories/{key}` | 업종명·질문/브랜드 수 |
| 지역 질문 목록·게이트 | `GET /categories/{key}/questions?region_id={uuid}` | 질문 slug·게시 여부 |
| 이번 주 응답·인용·4주 셀 | `GET /questions/{slug}/results?region_id={uuid}&week=` | 6 AI 언급 지도·인용 출처 유형·4주 언급률 |
| 4주 순위 추이(상위 10 + 우리) | `GET /questions/{slug}/history?region_id={uuid}&weeks=5[&entity=]` | 순위 추이 SVG·급상승 경쟁사 |
| 브랜드 검색 | `GET /entities/search?q=&region_id={uuid}` | 우리 브랜드 엔티티 매칭 |
| 지역 순위·점수·언급 | `GET /entities/{id}/overview?region_id={uuid}` | 순위/점수/10위 격차 |
| 인용 도메인 유형 | `GET /categories/{key}/citations?limit=50&urls=0` | 출처 유형 분류 |
| 전국 카테고리 벤치마크 | `GET /categories/{key}/matrix?limit=10` | 전국 AI 언급률 카드 |
| 방법론 | `GET /methodology` | 방법론 버전(v7.2) 표기 |

### GenRank.com 원본 페이지 딥링크 (`geo_doctor/links.py`)

| 데이터 | 원본 페이지 URL 규칙 | 화면 위치 |
|---|---|---|
| 질문 순위·4주 추이·인용 출처 | `https://www.genrank.com/ko-kr/q/{question_slug}` | 진단 상단·요약 카드·추이/출처/경쟁사 카드 헤더·처방전 섹션 헤더·푸터 |
| 지역×업종 결과 | `https://www.genrank.com/ko-kr/c/{category_key}/r/{region_slug}` | 진단 조건 사이드바·요약 카드·처방전 상단·공유 |
| 카테고리 전체 순위 | `https://www.genrank.com/ko-kr/c/{category_key}` | 진단 사이드바·전국 벤치마크·공유 |
| 브랜드(엔티티) 페이지 | `https://www.genrank.com/ko-kr/e/{name slug}-{region_slug}` (예: `.../e/bls%EC%9D%98%EC%9B%90-%EB%B3%B8%EC%A0%90-seoul-gangnam`) | 요약 카드·사이드바·처방전 상단/푸터·공유 |
| 인용 출처 색인·지역 지수·방법론 | `/ko-kr/sources` · `/ko-kr/r` · `/methodology` | 데이터 출처 카드·전역 푸터·헤더 `GenRank.com ↗` |

---

## 🖼 화면 — 라이브 배포 실측 스크린샷 (모바일 390×844 · 데스크톱 1440×900)

실데이터(live) 모드로 배포된 라이브 URL을 Chromium으로 실제 렌더링해 캡처한 화면입니다(`docs/screenshots/`).

| 홈 (첫 화면 = 주간 1답변 역전 작전실) | 주간 작전서 (`/battle/...` 실행 브리프) | 진단 결과 (작전 카드·불일치·발견 3) | 처방전 (실행 브리프·체크리스트) |
|---|---|---|---|
| ![홈 모바일 390×844](docs/screenshots/live-home-mobile-390x844.png) | ![작전서 모바일 390×844](docs/screenshots/live-battle-mobile-390x844.png) | ![진단 모바일 390×844](docs/screenshots/live-diagnose-mobile-390x844.png) | ![처방전 모바일 390×844](docs/screenshots/live-prescription-mobile-390x844.png) |
| ![홈 데스크톱 1440×900](docs/screenshots/live-home-desktop-1440x900.png) | ![작전서 데스크톱 1440×900](docs/screenshots/live-battle-desktop-1440x900.png) | ![진단 데스크톱 1440×900](docs/screenshots/live-diagnose-desktop-1440x900.png) | ![처방전 데스크톱 1440×900](docs/screenshots/live-prescription-desktop-1440x900.png) |

- 공유 카드: `docs/screenshots/live-share-mobile-390x844.png` · `docs/screenshots/live-share-desktop-1440x900.png`
- 전체 페이지(스크롤 전체) 모바일 캡처: `docs/screenshots/live-home-mobile-full.png` · `live-battle-mobile-full.png` · `live-diagnose-mobile-full.png` · `live-prescription-mobile-full.png`
- 대표 OG 이미지(1200×630, 홈 `og:image`): `docs/screenshots/og-image-1200x630.png` ← 서버 `GET /og-image.png` 200 OK · 진단·처방전·작전서·공유의 `og:image`는 브랜드별 `/share-card/{region}/{category}/{brand}.png`(1200×630)
- 모바일 390×844에서 가로 오버플로 0 · 콘솔 에러 0 · 글꼴 크기 10.5px 이상 · 44px 이상 터치 영역 · sticky 하단 CTA(처방전) · 시뮬레이터 결과 1열 카드

### 검색 노출 (SEO · 공유 미리보기)
- 모든 페이지 `<head>`에 페이지별 `<title>`·`<meta name=description>` · `og:title` · `og:description` · **`og:image`**(홈 `/og-image.png`, 진단·처방전·작전서·공유는 브랜드 공유 카드 PNG 절대 URL) · `og:url` · `og:image:width/height/alt` · `twitter:card=summary_large_image` · `twitter:title/description/image` · `link rel=canonical` · `application/ld+json`(WebApplication, `isBasedOn` GenRank.com) · `robots: index,follow` · `theme-color`.
- `GET /og-image.png` → 200 OK `image/png` (1200×630), `GET /robots.txt`(Sitemap 안내), `GET /sitemap.xml`(홈·진단·처방전·작전서·공유 13 URL).

---

## 🚀 v3 추가 보강(2026-12-22, 2차 재제출) — 남은 감점 대응

| 2차 심사에서 지적된 포인트 | v3 개선 |
|---|---|
| 사용자와 문제 — “소상공인과 마케터처럼 넓게 적혀 있고, 여는 구체적 순간이 정해지지 않음” | **페르소나·순간을 한 문장으로 고정**: “매주 월요일 오전 9시 새 측정 주 공개 직후, 이번 주에 무엇을 올릴지 정하기 전 10분 · 서초구 치과 원장”을 README §1·첫 화면·설명문에 반영 |
| 데이터의 새 쓰임 — “GenRank 데이터만으로 계산(다른 기능을 엮지 않음)” | **일정 연계**: 처방전에서 `GET /calendar/{region}/{category}/{brand}.ics` → 다음 주 월요일 09:00(KST) 알림 + 체크리스트·처방전 링크가 담긴 **iCalendar(.ics) 파일**을 내려받아 Google/Apple 캘린더에 바로 저장 |
| 데이터의 새 쓰임 — “이 서비스가 아니면 알 수 없던 사실이 두드러지지 않음” | 진단 결과에 **‘데이터에서 바로 찾은 발견 3가지’** 카드 추가: ① 10위 격차·1답변 역전 조건과 1순위 AI×채널 ② 1위 vs 10위 “답변 N개 차 vs 점수 X점 차 → 언급 횟수보다 어느 AI에서 불리느냐(가중치 1위)” ③ 이번 주 인용의 X%가 특정 채널 유형·상위 도메인 → 공략 순서 |
| GenRank.com 연결 — “각 자료 옆의 구체적인 원본 링크는 확인되지 않음” | 온도계·6 AI 지도 카드 헤더까지 **`GenRank 원본 ↗`** 링크 추가 (요약·시뮬레이터·추이·출처·경쟁사·벤치마크·처방전 4개 섹션·푸터 전부) |
| 안정성 — “느린 응답을 화면에서 알리는 처리 없음” | 홈에서 진단을 누르면 **버튼이 “AI 6곳 응답 분석 중… (실데이터 최대 15초)”로 바뀌고 helper 문구·`aria-busy=true`** 표시. API 실패 시 저장본 폴백 배너는 그대로 |
| 디자인과 만듦새 — “화면 자료가 없어 글꼴·여백·색을 확인하기 어렵다” | README에 **디자인 시스템(색·글꼴·크기·여백·터치 타깃·접근성) 실측 수치**를 명시하고, `docs/screenshots/` 라이브 캡처 12장 유지 |

### 디자인 시스템 (모바일 우선 실측)

| 항목 | 기준 |
|---|---|
| 색 | 주색 `#0F766E` · 진한 `#115E59` · 민트 `#CCFBF1` · 앰버 `#D97706/#FEF3C7` · 로즈 `#E11D48` · 배경 `#F6F9F8` · 본문 `#0F172A` · 보조 `#64748B`. **보라·파랑 그라데이션·이모지 아이콘·빛나는 유리 카드 미사용**(아이콘은 인라인 SVG, 차트는 서버 렌더 SVG) |
| 글꼴 | Pretendard → Noto Sans KR → Apple SD Gothic Neo → system-ui. 본문 14px/1.5, 모바일 최소 10.5px, 카드 제목 16.5~18px, 히어로 26px(데스크톱 31px), 숫자 `tabular-nums`, 굵기 800 중심 |
| 여백·격자 | 모바일 390×844 단일 컬럼(좌우 16px, 카드 padding 16px, 카드 radius 20px, 그림자 `0 6px 18px rgba(15,23,42,.08)`). ≥1024px: 좌측 사이드바 280px sticky + 대시보드 2·3열 그리드, 컨테이너 1240px |
| 터치·내비 | 모든 버튼·입력 최소 44px(홈 CTA 50px), 하단 바텀시트(지역·업종·브랜드 검색), 처방전 sticky 하단 CTA, 헤더 sticky + `scroll-margin-top:76px` |
| 모바일 가독성 | 시뮬레이터 결과 1열 카드, 6 AI 지도 헤더 `브리핑/개요/AI 탭` 약어+abbr, 표 폭 27:73, 차트 축 11px/`#475569`, 급상승 경쟁사 스파크라인 56px — **390px 실측 scrollWidth 390 = innerWidth 390(가로 오버플로 0)** |
| 접근성·인쇄 | `:focus-visible` 2px 아웃라인, `aria-label`/`role=img`/`aria-live`, `prefers-reduced-motion`, `@media print` A4 처방전 |

---

## 🚀 이번 v2 보강(2026-12-22)에서 바뀐 것 — 1차 심사 감점 대응

| 1차 감점 포인트 | v2 개선 |
|---|---|
| GenRank.com 연결 (+5) — 데이터 화면에 원본 링크 없음 | `geo_doctor/links.py` 딥링크를 진단·처방전·공유·홈·푸터 모든 데이터 영역에 삽입 (질문·지역 결과·카테고리·브랜드·출처). 1차 감점의 원인(링크 부재)을 직접 해소 |
| 검색 노출 — `og:image` 없음 (0/3) | 대표 OG 이미지 PNG(1200×630) 제작·서빙(`/og-image.png`, 200 OK) + `og:image`/`og:title`/`og:description`/`twitter:card`/canonical/JSON-LD + `robots.txt`·`sitemap.xml` |
| 디자인과 만듦새 (+3.3) — 모바일 실측 자료 없음 | Playwright 390×844·1440×900 실측 캡처를 `docs/screenshots/`와 위 README에 수록. 모바일 가독성 수정: 시뮬레이터 결과 1열 카드화, 6 AI 지도 헤더 라벨 정리(브리핑 등)·열 폭 확대, 차트 축 글꼴 11px/대비 강화, 급상승 경쟁사 줄바꿈 정리, 전국 벤치마크 중복 부제 제거 |
| README 실행 명령·호출 API 경로 미확인 (0.5/3) | README 최상단에 Quick start 명령, 실제 호출 API v2 경로 표, 라이브 URL, 모바일/데스크톱 스크린샷, 기존 대시보드와 다른 점 표를 배치 |
| 독창성 0 · 데이터의 새 쓰임 · 사용자와 문제 — “흔한 진단 대시보드·첫 화면은 입력 폼” | **AI 순위 역전 처방 시뮬레이터**를 홈 첫 화면·진단 결과·처방전 3곳에 배치(홈 첫 화면에서 6 AI 칩·1/2/3답변 클릭 → 예상 점수·역전 판정 즉시 갱신). 진단 결과에도 요약 바로 아래 시뮬레이터 카드. 처방전·체크리스트 **텍스트 복사 버튼** 추가 |
| 안정성 — 느린 응답 안내(1/3)·새 측정 주 갱신 절차 | 로딩 안내 문구 보강(`sim-sub`·`예상 GenRank 점수 (추정)` 표기), README에 주간 스냅샷 갱신 절차(§9)와 실패 시 자동 폴백 명시 |

---

## 1. 문제와 사용자

| 항목 | 내용 |
|---|---|
| **누구** | 서울 서초구에서 치과를 운영하며 직원 2~3명과 함께 홍보(플레이스·블로그·인스타)를 직접 챙기는 원장 — 또는 동네 가게를 직접 홍보하는 1인 마케터 |
| **언제** | 매주 월요일 오전 9시, 새 측정 주 순위가 공개된 직후 이번 주에 무엇을 올릴지 정하기 전 10분 |
| **무엇이 문제인가** | AI 6곳이 각각 우리를 얼마나 부르는지, 어떤 출처를 인용하는지, 10위까지 몇 점·몇 답변이 남았는지, 지난 4주 동안 누가 급상승했는지를 한눈에 보기 어렵다 |
| **GEO 닥터가 하는 일** | GenRank.com API v2의 지역 질문 결과·4주 셀·인용 출처·주차별 순위·패널 가중치를 교차 계산해 **“어느 AI에서, 어떤 채널을, 이번 주에 먼저 보강할지”**를 처방전 한 장으로 정리한다 |

회원가입·로그인 없이 **지역 · 업종 · 우리 브랜드 3개**만 고르면 됩니다. 입력값·최근 본 진단·주간 체크리스트는 브라우저 `localStorage`에만 저장됩니다.

---

## 2. 핵심 기능 (공모전 핵심 조건 대응)

### ① 10위 역전 입소문 처방전 — 액션 플랜 + 체크리스트 + 출처 도메인 공략 우선순위
- **① 순위 진단**: “10위 하루플란트치과의원 10.7점 · 5/24” vs “우리 81도치과교정과치과의원 10.3점 · 4/24” → **“10위권 진입까지 0.4점 · 언급 5/24 vs 4/24 (1답변 차이)”**
- **② 누락된 AI 패널**: 이번 주 응답에 우리 브랜드가 없는 AI를 가중치 높은 순으로 표시(서초 예: 6/6곳 누락, 4주 누적 4/24)
- **③ 공략 출처 유형**: 서초 응답 인용 38개 중 리뷰·중개 27/38(71.1%), 지역 전문 5/38(13.2%), 자사 홈페이지 4/38(10.5%), 포털 1/38(2.6%), 기타 1/38(2.6%) + 도메인별 횟수
- **④ 급상승 경쟁사**: 4주(2026-49→52) 순위 변화 — 젊어지는치과의원 50→6(+44, 88.0%), 하루플란트치과의원 26→10(+16, 61.5%), 고르다치과의원 강남점 18→7(+11, 61.1%)
- **다음 주 처방 체크리스트**: 위 데이터에서 확인된 항목만 결정적 규칙으로 최대 5개 생성. 체크 상태는 `localStorage`(`geodoctor:checklist:*`)에 저장됩니다.

### ② 1답변 역전 시뮬레이터 — “어느 AI × 어떤 채널이 가장 효율적인가”
- 공략 AI(6곳)와 추가로 확보할 답변 수(1·2·3답변)를 고르면 **4주 언급·예상 GenRank 점수(추정)·10위 역전 여부·이번 주 누락 AI 수**가 즉시 바뀝니다(JS, 서버 `simulate()`와 동일 공식).
- **역전 효율 = AI 가중치 × (1 − 우리 4주 언급률) × 해당 AI 인용 중 채널 유형 점유율** (0~100 지수)
  - 서초 치과 2026-52 기준: **1위 ChatGPT × 자사 홈페이지(18.0)** → **2위 네이버 AI 브리핑 × 지역 전문 사이트(16.5)** → 3위 구글 AI 개요 × 리뷰·중개(9.2, 이번 주 인용 추출 없음 → 전체 인용 유형 기준) → 4위 네이버 AI 브리핑 × 포털(8.3) → 5위 네이버 AI 탭 × 리뷰·중개(8.3)
  - 예: 네이버 AI 브리핑에서 1답변 추가 → 4/24(16.7%) → **5/24(20.8%)**, 예상 10.3점 → **12.4점(추정)** > 10위 10.7점 → **“10위 역전 예상 ✓”**, 누락 6곳 → 5곳
  - 공식·추정치임을 화면과 각주에 명시하고, GenRank.com 공식 점수가 아님을 표기합니다.

### ③ 즉시 실행 도구
- **공유 카드 PNG**: `/share-card/{region}/{category}/{brand}.png?ratio=og` (1200×630) · `?ratio=square` (1080×1080). 하단에 `출처: GenRank.com · 2026-52 (2026-12-20)`과 `AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)` 고정.
- **복사/공유**: 공유 페이지에서 링크 복사, X 공유, Web Share API(없으면 링크 복사로 대체).
- **PDF/인쇄**: 처방전 페이지 `?print=1`(A4 인쇄용 CSS) + `인쇄 / PDF로 저장` 버튼.
- **주간 체크리스트 저장**: 처방전 체크박스 → `localStorage` 유지.

### ④ 정직한 예외 상태 (0으로 채우지 않음)
| 상태 | 트리거 | 화면 |
|---|---|---|
| 순위권 밖 | 명단에 없음/`rank=null` | `순위권 밖 · 점수 미공개`, 10위 점수·언급만 제시, 과장 금지 문구 |
| 지역 미게시 | `leaves[].published=false` 또는 `gate.published=false` | 앰버 카드 + 가까운 공개 지역 3곳 추천 |
| 전주 비교 정보 없음 | `previous_rank=null` | “전주 비교 정보 없음”, 상승률 계산 안 함 |
| 표본 부족 | `trials4w < 8` 또는 `gate.weeks < 2` | “표본이 적어 참고용이에요” |
| 언급 우위인데 점수 열세 | 예: 강남 피부과 BLS의원 4/24 vs 10위 3/24, 점수 7.9 vs 8.0 | “점수는 언급 횟수만이 아니라 가중치·순서로 매겨져요” 안내 |
| 집계 중/API 오류 | 라이브 호출 실패 | 마지막 저장본(2026-52)으로 정상 동작 + 상단 배너 |

---

## 3. 화면 및 라우트

| 라우트 | 화면 | 설명 |
|---|---|---|
| `/` | 주간 작전실 (홈) | **리드(“이번 주, 딱 1곳만 뒤집으세요.”) → 작전 슬립**(좌: 역전 타깃·6 AI 칩·1/2/3답변 시뮬레이터, 우: 원클릭 주간 실행 브리프) **→ 내 브랜드 입력(검색 시트·빠른 예시) → AI 불일치 인덱스 · 발견 3 → 작동 순서 → 신뢰 지표** |
| `/battle/{region}/{category}/{brand}` | **주간 1답변 역전 작전서 (v4 신설)** | 이번 주 뒤집을 1곳(AI × 채널), 6 AI 링크 칩(어디서 답변이 늘면 뒤집히는지), 실행 브리프 3단계(어디에·무엇을(문단+FAQ)·언제 확인), 복사·`.md`·`.ics`, AI별 1답변 레버리지, 불일치 인덱스·발견 3, GenRank 원본 링크. `?surface=&extra=`, `?print=1` 인쇄용 |
| `/diagnose/{region}/{category}/{brand}` | 진단 결과 + 대시보드 | 이번 주 뒤집을 1곳 작전 카드 → 발견 3 → 불일치 인덱스 → 시뮬레이터 → 온도계·6 AI 지도·4주 추이·출처 유형·급상승 경쟁사·전국 벤치마크 |
| `/prescription/{region}/{category}/{brand}` | AI 입소문 처방전 + 실행 브리프 | 처방전 종이(실행 브리프 3단계·문단·FAQ·4섹션·면책), 다음 주 체크리스트, 시뮬레이터, 저장/공유. `?print=1` 인쇄용 |
| `/share/{region}/{category}/{brand}` | 공유 카드 & 예외 안내 | 카드 PNG 미리보기·저장(OG/정사각)·링크 복사·X 공유·더보기, 순위권 밖/지역 미게시 안내 카드 |
| `/api/health` | 헬스체크 | 모드(`demo`/`live`), 주차, 방법론, manifest SHA 검증, 배너, `appVersion` |
| `/api/index` | 검색 인덱스 | 지역·업종·브랜드 목록(브라우저 검색용, 키 없음) |
| `/api/diagnosis/{region}/{category}/{brand}` | 진단 JSON | 화면과 동일한 교차 계산 결과 + `battle`·`disagreement`·`discoveries` |
| `/api/battle/{region}/{category}/{brand}?surface=&extra=` | **작전서 JSON (v4 신설)** | `battle`(역전 타깃·AI별 레버리지) · `disagreement`(불일치 인덱스) · `discoveries`(발견 3) · `brief`(문단·FAQ·마크다운) |
| `/api/simulate/{region}/{category}/{brand}?surface=&extra=` | 시뮬레이터 JSON | 1답변 역전 계산 |
| `/battle/{region}/{category}/{brand}.md` | **브리프 Markdown (v4 신설)** | `text/markdown` 실행 브리프(문단·FAQ 3문항·확인 일정·출처) |
| `/share-card/{region}/{category}/{brand}.png?ratio=og\|square` | 공유 카드 PNG | Pillow 서버 렌더 · 진단·처방전·작전서·공유의 `og:image` |
| `/og-image.png` | 대표 OG 이미지 | 1200×630 PNG · 홈 `og:image`/`twitter:image` 대상 |
| `/calendar/{region}/{category}/{brand}.ics` | 주간 리마인드 캘린더 | 다음 주 월요일 09:00(KST) VEVENT + 30분 전 알림 + 체크리스트·처방전 URL (iCalendar) |
| `/robots.txt` · `/sitemap.xml` | 검색 노출 | 크롤러 안내 · 홈·진단·처방전·작전서·공유 13개 URL |

모바일 390×844(단일 컬럼) 우선, 데스크톱 1440×900에서 사이드바+대시보드로 확장됩니다. Pretendard 미설치 환경에서도 `Noto Sans KR`/`Apple SD Gothic Neo`/`Malgun Gothic`/system-ui로 자연스럽게 대체됩니다. 아이콘·차트는 모두 인라인 SVG/CSS로 외부 CDN 없이 동작합니다.

---

## 4. 데이터: 2026-52 실측 스냅샷 (데모 모드)

`data/snapshots/ko/2026-52/`는 2026-12-21에 **로그인 없이 공개된 GenRank.com 2026-52주(에디션 2026-12-20, 방법론 v7.2) 페이지**에서 확인한 실측값을 `scripts/build_demo_snapshots.py`로 정규화한 것입니다. API가 게시하지 않는 파생 지표(언급률·점유율·효율 지수)는 아래 5장 공식으로 앱이 직접 계산합니다.

| 지역×업종 (질문 slug) | 우리 브랜드 예시 | 우리 순위·점수·4주 언급 | 10위 | 1위 | 이번 주 응답 등장 |
|---|---|---|---|---|---|
| 서울 서초구 · 치과 (`services-health-dental--seoul-seocho`) | 81도치과교정과치과의원 | #12 · 10.3점 · 4/24 (16.7%) | 하루플란트치과의원 10.7점 · 5/24 (20.8%) | 연세굿데이치과 양재점 39.5점 · 10/24 (41.7%) | 0/6곳 (4주 4/24) |
| 서울 강남구 · 피부과 (`services-health-dermatology--seoul-gangnam`) | BLS의원 본점 | #11 · 7.9점 · 4/24 (16.7%) | 도곡양재차앤박피부과 8.0점 · 3/24 (12.5%) | 아름다운나라피부과의원 26.1점 · 7/24 (29.2%) | 1/6곳 (네이버 AI탭) |
| 서울 마포구 · 카페 및 베이커리 (`places-cafes--seoul-mapo`) | 코페아 신드롬 | #11 · 9.3점 · 2/24 (8.3%) | 숲길 holzwege 9.8점 · 2/24 (8.3%) | 프릳츠 도화점 62.9점 · 18/24 (75.0%) | 0/6곳 (4주 2/24) |

- **AI 패널 6곳과 가중치(지역)**: 네이버 AI 브리핑 33% · ChatGPT 18% · Claude 13% · 구글 AI 개요 13% · Gemini 12% · 네이버 AI탭 11% (합 100%, 공개 질문 페이지 가중치 기준. 라이브 모드는 `GET /models?scope=regional`의 `weight`를 사용).
- **우리 브랜드 4주 셀(AI별)**: 81도치과 = AI 브리핑 1, Claude 1, Gemini 1, AI 탭 1, ChatGPT 0, 구글 AI 개요 0 (합 4/24) · BLS의원 = 구글 AI 개요 1, AI 탭 3 (합 4/24) · 코페아 신드롬 = AI 브리핑 2 (합 2/24).
- **공개 출처 URL**:
  - https://www.genrank.com/ko-kr/q/services-health-dental--seoul-seocho
  - https://www.genrank.com/ko-kr/q/services-health-dermatology--seoul-gangnam
  - https://www.genrank.com/ko-kr/q/places-cafes--seoul-mapo
  - 각 지역 엔티티 페이지(`/ko-kr/e/...-seoul-seocho`, `...-seoul-gangnam`, `...-seoul-mapo`)의 “질문별 AI 서비스 언급” 표
- **예외 상태 예시(실측 아님, `dataOrigin=demo-exception-state`)**:
  - `seoul-seocho / services-health-dental / demo-oob-seocho` — “서초새봄치과의원(예시)”, 순위권 밖 상태 UI 확인용
  - `seoul-yongsan / services-health-dental / x` — 지역 미게시 상태 UI 확인용(가까운 공개 지역 예시: 서울 강남구·송파구·마포구)
- **기타 표기**: 공개 페이지 추출본에 구글 AI 개요 응답의 인용 출처가 없어 해당 응답의 `citations`는 빈 배열로 두었습니다(0으로 꾸미지 않음). 전국 치과 벤치마크(서울대학교치과병원 27/120=22.5%, 잘해주는치과 4/120=3.3%·5개 AI 미언급 등)는 공개 카테고리 페이지 기준입니다.

---

## 5. 교차 계산 로직

모든 계산은 `geo_doctor/derive.py`의 순수 함수(네트워크 없음)이며 `tests/test_geo_doctor.py`가 손계산과 1:1 대응합니다.

1. **4주 언급률 / 온도**: `mentionRate4w(e) = Σ_model mentions4w(e, m) ÷ Σ_model trials4w` (지역 한국어 주간은 AI 6곳 × 4주 = 24답변).
2. **10위 격차**: `gapScore = score(10위) − score(우리)` (숫자이면 반올림 1자리), `gapMentions = mentions4w(10위) − mentions4w(우리)`. 우리가 10위 안이면 바로 위 순위와 비교. 10위 진입은 `rank`가 10 이상일 때.
3. **AI 6곳별 온도/누락**: `rate4w(m) = mentions4w(m)/trials4w(m)`, 이번 주 등장 여부는 `responses[m].entities[]`에 우리 id 포함 여부. 누락 패널 = 이번 주 미등장 AI를 가중치 내림차순.
4. **공략 출처 유형 점유율**: 이번 주 6개 응답의 `citations[]`를 도메인 유형으로 집계(항목 단위). API 9유형에 더해 `specialty`(지역 전문 사이트, 예: dentstat.com·baram.live)와 `official`(자사 홈페이지)을 구분. `share(T) = count(T) / Σ count`.
   - 서초 검산: 리뷰·중개 27(map.naver.com 10 + place.naver.com 10 + my-doctor.io 5 + modoodoc.com 2) + 지역 전문 5(dentstat.com) + 자사 홈페이지 4(seocholdent.com·jsdent.quv.kr·topimplant.co.kr·gounsdental.com) + 포털 1(blog.naver.com) + 기타 1(mediwelfare.net) = **38** → 71.1% · 13.2% · 10.5% · 2.6% · 2.6%.
5. **급상승 경쟁사**: 4주 창의 첫 주 `w0`와 현재 `wt`에 대해 `delta = rank(w0) − rank(wt)`(양수=상승), `riseRate = delta / rank(w0) × 100`. `rank(w0)=null`은 전주 비교 정보 없음(상승률 계산 금지), 이탈은 분리. `delta` 내림차순 → `riseRate` → 현재 순위 → 상위 3곳. 우리 브랜드는 제외.
   - 서초 검산: 젊어지는치과의원 50→6 (+44, 88.0%), 하루플란트치과의원 26→10 (+16, 61.5%), 고르다치과의원 강남점 18→7 (+11, 61.1%).
6. **1답변 역전 시뮬레이터**:
   - `deficit(m) = 1 − rate4w(m)`, `우선순위(m) = weight(m) × deficit(m)`
   - `역전 효율(m, T) = weight(m) × deficit(m) × share(T | m) × 100` — `share(T | m)`은 이번 주 그 AI 응답의 인용 중 채널 유형 점유율. 그 AI의 인용 목록이 비면 전체 응답 인용 유형 비율로 대체하고 화면에 “전체 인용 유형 기준”으로 표시.
   - `답변 추가 추정`: 선택 AI에서 `k`답변 추가 시 4주 언급 `min(4, mentions4w(m)+k)` 증가, `예상 점수(추정) = 우리 점수 + (10위 점수 ÷ 10위 4주 언급) × (weight(m) ÷ maxWeight) × 추가 답변 수` (1자리 반올림). 점수는 언급 순서·가중치에 따라 달라지므로 공식 점수가 아닌 참고 추정치임을 명시.
   - 서초 기본값(AI 브리핑 1답변): 10.3 + (10.7/5) × (0.33/0.33) × 1 = **12.4점(추정)** → 10.7점 상회.
7. **다음 주 처방(체크리스트)**: ① 상위 누락 AI×채널 조합 2개(도메인 근거 포함) ② 출처 유형 상위 보강 ③ 급상승 경쟁사(+50% 이상 강조) ④ 자사 홈페이지 구조화(인용이 있을 때만) — 데이터에서 확인된 항목만 최대 5개.
8. **비선형 점수 주의**: 11위 서울리마치과의원(3/24, 10.4점)이 12위 81도치과(4/24, 10.3점)보다 언급이 적어도 점수가 높을 수 있습니다. 점수는 언급 횟수만의 함수가 아니므로 `gapScore`와 `gapMentions`를 별도 지표로 표기하고, 체크리스트·시뮬레이터 문구에서 “1답변 = 1점”처럼 환산하지 않습니다.

### 서초구 치과 손계산 검산표 (2026-52)

| 항목 | 계산 | 결과 |
|---|---|---|
| 우리 4주 언급률 | 4 ÷ 24 × 100 | **16.7%** |
| 10위 하루플란트 언급률 | 5 ÷ 24 × 100 | **20.8%** |
| 1위 연세굿데이 언급률 | 10 ÷ 24 × 100 | **41.7%** |
| 10위 진입 점수 격차 | 10.7 − 10.3 | **0.4점** |
| 10위 진입 언급 격차 | 5 − 4 | **1답변** |
| 전주 대비 순위 변화 | 9 − 12 | **−3 (▼3)** |
| 6 AI 지도 | 1~3위 각 3/6곳, 우리 0/6곳 | 일치 |
| 인용 유형 합계 | 27+5+4+1+1 | **38 (100%)** |

---

## 6. 실데이터 전환 (`GENRANK_API_KEY` 설정 시)

`geo_doctor/live.py`의 `build_snapshot_from_api()`가 서버에서 아래 엔드포인트를 호출해 데모 스냅샷과 같은 정규화 스키마로 변환합니다. 호출은 모두 서버(Flask 프로세스·배치 스크립트)에서만 일어나며 브라우저는 API를 직접 호출하지 않습니다(API에 CORS 헤더 없음).

| 용도 | 엔드포인트 |
|---|---|
| AI 패널 가중치 | `GET /models?scope=regional` |
| 지역 목록·게시 게이트 | `GET /regions` |
| 카테고리 상세 | `GET /categories/{key}` |
| 지역 질문·게이트 | `GET /categories/{key}/questions?region_id=` (UUID) |
| 이번 주 응답·인용·4주 셀 | `GET /questions/{slug}/results?region_id=` (UUID) |
| 4주 순위 추이(상위 10 + 우리) | `GET /questions/{slug}/history?region_id=&weeks=5[&entity=]` (UUID) |
| 우리 브랜드 id 찾기 | `GET /entities/search?q=&region_id=` (UUID) |
| 지역 순위·점수 | `GET /entities/{id}/overview?region_id=` (UUID) |
| 인용 도메인 유형 | `GET /categories/{key}/citations?limit=50&urls=0` |
| 전국 벤치마크(선택) | `GET /categories/{key}/matrix?limit=10` |
| 방법론 | `GET /methodology` |

- 응답은 `ETag`/`If-None-Match`와 메모리 캐시(기본 300초, `/runs` 60초)로 재사용하며, 라이브 결과는 5분간 캐시합니다.
- **실서버 검수 반영(B1~B6, B8)**:
  - **B1 (시뮬레이터 채널 표시)**: `build_simulator()`의 `surfaceCards[].channels`에 콤보 딕셔너리가 아닌 채널 유형 목록(`label`·`count`·`total`·`pct`·`topDomains`)을 넘겨, 화면의 `2/undefined건 (NaN%)` 오류를 제거했습니다. 단위 테스트·검증 스크립트·Playwright(HTML/DOM/시뮬레이터 채널 목록)에 `NaN`/`undefined` 0건 회귀 검사를 넣었습니다.
  - **B2 (region_id UUID)**: 실제 API v2는 `region_id`에 slug가 아닌 UUID(`regions[].id`, 상위 서울 `parent_id` 포함)를 요구합니다. `/regions` 응답의 `reg.id`(UUID)를 모든 호출(`/categories/{key}/questions`, `/questions/{slug}/results`, `/questions/{slug}/history`, `/entities/search`, `/entities/{id}/overview`)에 넘기고, `_nearby_regions`도 UUID 기준으로 같은 시·도(`parent_id`)를 찾습니다. 화면 링크용 지역 `id`는 slug를 유지합니다.
  - **B3 (score=None 500 장애)**: `templates/_macros.html`의 6 AI 지도 행이 `row.score is none`일 때 `점수 미조회`로 렌더하도록 가드했고, 실데이터 빌더는 상위 3위(6 AI 지도 행)와 10위의 `score`/`mentions4w`를 `/entities/{id}/overview`로 조회합니다.
  - **B4 (실데이터 순위표·전주 대비·패널 모델)**: `/questions/{slug}/history`가 교차 모델 순위 포인트를 주지 않으면 `entities` 순서(1~10위)를 최신 순위로 사용하고, 1·10위(및 상위 3위)는 overview로 `score`/`mentions`를 조회하며, `cells_4w`는 패널 6개 모델만 집계합니다. 전주 비교가 없을 때는 `previousRank=null` → **“전주 비교 정보 없음”**으로 표시합니다(`신규 진입` 문구 제거).
  - **B5 (실제 model_id 라벨)**: `serpapi/naver-ai-overview`→AI 브리핑, `serpapi/google-ai-overview`→AI 개요, `serpapi/naver-ai-mode`→AI 탭 등 실제 `/models?scope=regional` `model_id`와 영문 이름(Briefing/Overview/AI Tab/AI Mode)을 `labels.MODEL_SHORT`·`model_short_name()`에 매핑했습니다.
  - **B5 잔여 (영문 모델명 비노출)**: 실서버가 `Naver AI Briefing`·`Google AI Overview` 같은 영문 전체 이름을 내려줄 때 영어 이름이 화면에 새지 않도록, 다음 주 체크리스트 제목은 `c['surfaceShort']`(예: `AI 브리핑 공략 — …`), 처방전 '누락된 AI 패널' 배지는 `s.shortName`, 시뮬레이터 결과·우선순위 콤보·표 머리·전국 벤치마크 안내 문구도 한국어 짧은 이름(`shortName`/`surfaceShort`/`model_short_name()`)을 쓰도록 정리했습니다. `shortName`이 비어 있는 스냅샷도 `MODEL_SHORT` 매핑으로 한국어 짧은 이름을 채웁니다.
  - **B6 (점수 반올림)**: overview 점수 생값(예: `10.317`)은 `round(score, 1)`로 소수점 1자리 반올림해 저장·표시합니다(진단·공유·처방전 템플릿과 공유 카드 PNG 모두 `%.1f` 형식).
  - **B8 (429 한도·캐시)**: `genrank_client.py`가 429 `RATE_LIMITED`에서 `Retry-After` 헤더를 기준으로 한 지수 백오프(`max(Retry-After, base × 2^attempt)`, 기본 2회 재시도)로 재시도하고 `QUOTA_EXCEEDED`는 즉시 실패합니다. 쿼리 공백을 정규화한 캐시 키·ETag 재검증을 쓰며, 앱은 `GenRankClient`를 재사용하고 라이브 스냅샷 캐시 키를 브랜드명/ID 기준(`name:브랜드명` 우선)으로 정규화해 같은 브랜드를 ID로 부르든 이름으로 부르든 한 번만 빌드합니다.
- 네트워크 오류·401·429·503 등으로 실패하면 `error.code`만 화면 배너에 남기고 **마지막 저장본(2026-52 데모 스냅샷)으로 자동 폴백**합니다. 내부 오류·키는 사용자에게 노출하지 않습니다.
- 실제로 키를 넣어 호출하는 주간 배치는 `scripts/fetch_snapshots.py`입니다: `GENRANK_API_KEY=... python3 scripts/fetch_snapshots.py [--week 2026-12-27]` → `data/snapshots/ko/{weekLabel}/`에 원자적으로 저장하고 `manifest.json`에 파일 SHA-256을 기록합니다. (일요일 KST는 기본 한도가 낮으므로 월요일 이후에 실행하세요.)
- **라이브 빌더 검증**: 실제 키 없이도 `tests/test_geo_doctor.py`의 `FakeLiveClient`가 API 응답 모양의 가짜 데이터로 `build_snapshot_from_api()`를 돌려 데모와 같은 수치(12위·10.3점·16.7%·20.8%·0.4점·1답변·인용 38개)가 나오는지 확인합니다. 미게시 응답도 함께 검증합니다.

---

## 7. 로컬 실행법

요구 사항: **Python 3.12+** (Flask 3.1, Pillow, requests, gunicorn — Node.js 불필요)

```bash
cd geo-doctor

# 1) (권장) 가상환경
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate

# 2) 의존성 설치
pip install -r requirements.txt

# 3) (선택) 환경 변수 — 비워 두면 데모 스냅샷 모드
cp .env.example .env
# .env 에 GENRANK_API_KEY=... 를 적거나, 실행 시 환경변수로 전달:
# export GENRANK_API_KEY=...

# 4) 실행
python3 app.py                 # http://127.0.0.1:5000
# 또는 운영 서버
gunicorn -w 2 -b 0.0.0.0:8000 app:app
```

> `app.py`는 `os.environ`에서 `GENRANK_API_KEY`를 읽습니다. `.env` 파일을 자동으로 읽지 않으므로 셸에서 `export GENRANK_API_KEY=...`(또는 Docker/Render 환경변수)로 전달하세요. `python-dotenv`를 쓰고 싶다면 실행 전에 `set -a; source .env; set +a` 를 사용하면 됩니다.

### 검증 실행
```bash
# 1) 단위 테스트 (손계산·라이브 빌더)
python3 -m unittest discover -s tests -v

# 2) 서버를 띄운 상태에서 HTTP·정적·보안 검증 → verify_report.json
python3 app.py &   # 또는 다른 터미널에서 실행
python3 scripts/verify.py http://127.0.0.1:5000

# 3) (선택) 실제 브라우저 스크린샷 + 콘솔 에러 0건 + 상호작용 검증 → verify_screens.json
python3 scripts/screenshots.py http://127.0.0.1:5000   # playwright + chromium 필요
```

---

## 8. 환경 변수(`.env`) 설정

`.env.example` (키 이름만 두고 값은 비움):

```dotenv
GENRANK_API_KEY=
PORT=5000
```

- `GENRANK_API_KEY`: GenRank.com API v2 키. **서버 전용**. 비어 있으면 데모 스냅샷 모드, 값이 있으면 실데이터 모드.
- `PORT`: 로컬 개발 서버 포트(기본 5000). Docker/Render는 자체 `PORT`를 주입합니다.
- 실제 `.env` / `.env.local`은 `.gitignore`로 제외되어 있습니다. `.env.example`만 저장소에 포함됩니다.

---

## 9. 배포 가이드

이 프로젝트는 Flask 풀스택이라 **Docker가 바로 되는 플랫폼(Render·Fly.io·Google Cloud Run·Railway 등)** 에 그대로 배포합니다.

### Docker
```bash
docker build -t geo-doctor .
docker run -p 8000:8000 --name geo-doctor geo-doctor          # 데모 모드
# 실데이터: -e GENRANK_API_KEY=... (이미지에 키를 굽지 마세요)
docker run -p 8000:8000 -e GENRANK_API_KEY=... geo-doctor
```
`Dockerfile`은 `python:3.12-slim` + `fonts-noto-cjk`(공유 카드 한글 폰트) + gunicorn 2 workers/4 threads, `EXPOSE 8000`, `CMD gunicorn ... app:app`.

### Render
- 저장소 루트의 `render.yaml`을 그대로 사용(Blueprint, Docker 런타임, health check `/api/health`).
- 대시보드 → Environment → `GENRANK_API_KEY`를 **서버 전용 환경변수**로 입력(비워 두면 데모 모드).
- 배포 후 `https://<service>.onrender.com/api/health`로 `ok:true`, `mode` 확인.

### Google Cloud Run / Fly.io 등
- Cloud Run: `gcloud run deploy geo-doctor --source . --port 8000 --set-env-vars GENRANK_API_KEY=...`
- Fly.io: `fly launch`(Dockerfile 자동 감지) → `fly secrets set GENRANK_API_KEY=...` → `fly deploy`
- 플랫폼 공통: `PORT` 환경변수와 0.0.0.0 바인딩을 프로세스가 존중하도록 `Procfile`(`gunicorn --bind 0.0.0.0:$PORT ... app:app`)을 함께 두었습니다.

### 새 주차 스냅샷으로 갱신(운영)
1. 월요일 오전(KST)에 `GENRANK_API_KEY=... python3 scripts/fetch_snapshots.py` 실행 → `data/snapshots/ko/{weekLabel}/` 생성.
2. `geo_doctor/snapshots.py`의 `BASE_DIR`을 새 주차 폴더로 바꾸고(또는 새 폴더를 2026-52 자리에 배포) 재배포. `manifest.json`의 `latest`가 새 주차로 바뀌면 헤더 배지·푸터·공유 카드의 측정 주가 자동 치환됩니다.
3. 공개 질문 페이지가 새 주차로 넘어가기 전이면 이전 완료 주 스냅샷을 그대로 유지합니다(빈 값으로 덮어쓰지 않음).

---

## 10. API 키 보안 안내

- `GENRANK_API_KEY`는 **`geo_doctor/config.py`의 `os.environ.get("GENRANK_API_KEY")`** 에서만 읽습니다. 프론트엔드(`static/`, `templates/`)에서는 참조하지 않으며 빌드 번들·HTML·JS에 들어가지 않습니다.
- API 호출은 `geo_doctor/genrank_client.py`의 `Authorization: Bearer …` 헤더로 **서버 프로세스에서만** 이루어집니다. 브라우저는 `/api/*`와 정적 JSON만 읽습니다.
- 키는 로그·예외 메시지·`/api/health` 응답에 기록하지 않습니다(`apiKeyConfigured` 불리언만 노출). `GenRankClient.__repr__`는 키를 `***`로 가립니다.
- `.env`/`.env.local`은 `.gitignore`로 제외, `.env.example`만 저장소에 포함합니다. 실제 키 파일은 프로젝트에 존재하지 않습니다.
- `scripts/verify.py`가 `static/`·`templates/`에서 `GENRANK_API_KEY`·`Bearer`·키 접두 문자열 0건을, `.gitignore`의 `.env*` 제외와 서버 코드 전용 참조를 자동 검사합니다(검증 리포트 `security.*` 항목).
- 호스팅·Docker에서는 이미지 레이어에 키를 굽지 말고 **실행 시 환경변수/시크릿**으로 주입하세요.

---

## 11. 검증 결과

- `tests/test_geo_doctor.py`: 단위 테스트 **70건 전체 통과** (기존 서초 손계산 16.7%·20.8%·41.7%·0.4점·1답변·인용 38·급상승 3곳·시뮬레이터·전국 벤치마크·순위권 밖·라이브 빌더·미게시 + B1~B6·B8 회귀 + **v4 `V4BattlePlanTests`**: 역전 타깃·AI별 1답변 레버리지·불일치 인덱스·발견 3가치 실측값·주간 브리프 문단/FAQ·`/battle`·`.md`·`/api/battle`·페이지별 og:image/메타).
- `scripts/verify.py`: HTTP·정적·보안·SEO·브리프·브라우저 검증 **100개 항목 전 항목 PASS** → `verify_report.json` (NaN/undefined 0건, 영문 모델명 0건, 금지 지시문 0건, 키 노출 0건 포함).
  - `/api/health`, `/api/index`, `/api/diagnosis/...`, `/api/simulate/...`, `/api/battle/...`(v4 실측값 10여 항목), HTML 11개(홈·진단 3종·처방전·작전서 2종·공유·순위권 밖·미게시·404), 공유 카드 PNG 2종(1200×630·1080×1080) 크기·형식, 모든 페이지의 `출처: GenRank.com`·면책·데모 배너 문구, 페이지별 제목·설명·og:image, CSS 그라데이션 0건.
  - 프론트엔드 키 노출 0건, 금지 지시문 문구 0건.
- `scripts/screenshots.py` + `verify_screens.json`: 실제 로컬 서버를 Chromium(Playwright)으로 열어 **15개 화면 뷰포트 렌더링 200 · 콘솔 에러 0건 · 페이지 에러 0건 · 가로 오버플로 0건 · 화면 DOM NaN/undefined 0건 · 영문 모델명 0건**, 상호작용 7종(빠른 예시→진단 이동, 지역 시트 검색, **홈에서 AI 칩을 바꾸면 시뮬레이터·실행 브리프·복사 텍스트가 즉시 갱신(AI 브리핑 2답변 → 14.6점·지역 전문 사이트)**, 시뮬레이터 JS=서버 계산 + 채널 목록 표시 + 기본 결과 AI 이름 `ChatGPT`, 체크리스트 localStorage 유지 + 최근 본 진단 + 처방전 텍스트 복사, 링크 복사 토스트, **작전서 브리프·FAQ 클립보드 복사**) 통과.
- 스크린샷(`screenshots/`):
  - 모바일 390×844: `01_home_mobile_390x844.png`, `02_diagnosis_mobile_390x844.png`, `03_prescription_mobile_390x844.png`, `04_share_mobile_390x844.png`, `05_exception_out_of_rank_mobile_390x844.png`, `06_exception_unpublished_mobile_390x844.png`, `11_diagnosis_gangnam_mobile_390x844.png`, `12_diagnosis_mapo_mobile_390x844.png`, `17_battle_mobile_390x844.png`, `19_battle_gangnam_mobile_390x844.png` (+ 각 `*_full.png`)
  - 데스크톱 1440×900: `07_home_desktop_1440x900.png`, `08_dashboard_desktop_1440x900.png`(+full), `09_prescription_desktop_1440x900.png`, `10_share_desktop_1440x900.png`, `18_battle_desktop_1440x900.png`
  - 공유 카드 원본: `13_share_card_og_1200x630.png`, `14_share_card_square_1080x1080.png`
  - 시뮬레이터 화면: `15_simulator_mobile_390x844.png`, `16_simulator_desktop_1440x900.png`
- 라이브 실데이터(live) 확인: `/api/health` `mode:"live"` · `/api/battle/seoul-seocho/services-health-dental/81do-dental` 200(실호출 7.8초, `battle.target = ChatGPT × 기타(실API 채널 라벨)`, `flipsWithOneAnswer 6/6`, `disagreementPct 88`, 발견 `7/10 · 8.5점 · ×3.0` — 실응답 기준값) · `docs/screenshots/` 라이브 캡처 갱신.

---

## 12. 프로젝트 구조

```text
geo-doctor/
├── app.py                          # Flask 라우트(페이지·/battle·.md·API·공유 카드 PNG·캘린더·에러)
├── wsgi.py                         # WSGI 진입점
├── geo_doctor/
│   ├── config.py                   # GENRANK_API_KEY(os.environ) · 모드·배너
│   ├── links.py                    # GenRank.com 원본 페이지 딥링크(질문·카테고리·지역·브랜드·출처)
│   ├── labels.py                   # 한국어 라벨·유형·주차 표기
│   ├── derive.py                   # 순수 교차 계산(격차·온도·출처·급상승·시뮬레이터·체크리스트)
│   ├── battle.py                   # v4 주간 1답변 역전 작전실(역전 타깃·불일치 인덱스·발견 3·실행 브리프)
│   ├── charts.py                   # 서버 렌더 SVG(순위 추이·도넛·스파크라인)
│   ├── snapshots.py                # 정적 스냅샷 로더·manifest SHA 검증
│   ├── genrank_client.py           # 서버 전용 GenRank API v2 클라이언트(ETag 캐시)
│   ├── live.py                     # API 응답 → 정규화 스냅샷(실데이터 모드·폴백)
│   └── share_card.py               # Pillow 공유 카드 PNG(1200×630 / 1080×1080)
├── templates/                      # base, home, battle, diagnose, prescription, share, unpublished, error, _macros
├── static/css/app.css              # v4 에디토리얼 레이어(그라데이션 0 · 종이/잉크/솔잎/신호 4색) + 모바일·인쇄
├── static/js/app.js                # 입력 시트 · 최근 진단/체크리스트 localStorage · 시뮬레이터 · 주간 브리프 즉시 갱신
├── data/snapshots/ko/2026-52/      # manifest.json · index.json · pairs/*.json (실측 스냅샷 4종)
├── scripts/
│   ├── build_demo_snapshots.py     # 2026-52 공개 실측값 → 데모 스냅샷 생성
│   ├── fetch_snapshots.py          # GENRANK_API_KEY로 주간 스냅샷 갱신(서버 전용)
│   ├── verify.py                   # HTTP·정적·보안·SEO·브리프·단위 테스트 100항목 → verify_report.json
│   ├── screenshots.py              # Playwright 캡처 + 콘솔/상호작용 검증
│   └── build_og_image.py           # 대표 OG 이미지(1200×630 PNG) 생성 → static/og/
├── tests/test_geo_doctor.py        # unittest 70건
├── screenshots/                    # 실제 화면 캡처(홈·진단·작전서·처방전·공유·예외) + 시뮬레이터 + 공유 카드
├── docs/screenshots/               # 라이브 배포(실데이터 모드) 모바일·데스크톱 실측 캡처 + 대표 OG 이미지
├── docs/V4_EVIDENCE.md             # v4 변경·검증 증빙 모음
├── static/og/geo-doctor-og-1200x630.png  # 홈 og:image 대표 이미지(서버 200 OK)
├── requirements.txt · Dockerfile · Procfile · render.yaml
├── .env.example · .gitignore · LICENSE
├── verify_report.json              # 검증 리포트
├── verify_screens.json             # 브라우저 검증 상세
└── README.md
```

---

## 13. 출처 · 면책 · 라이선스

- **출처: GenRank.com** — 본 서비스는 GenRank.com API v2 데이터를 사용하며, 모든 화면 하단과 공유 카드에 측정 주와 출처를 표기합니다.
- **AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님)** — GenRank.com 점수는 AI 서비스 6곳의 답변에서 브랜드가 언급된 정도를 가중 합산한 값이며, 실제 의료·서비스 품질·매출 순위를 의미하지 않습니다. 진료·계약·금융 결정 전에는 직접 확인하세요.
- 본 서비스는 GenRank.com의 공식 서비스가 아니며, GenRank.com의 보증·제휴를 의미하지 않습니다(GenRank.com Terms of Service, section 3: https://www.genrank.com/terms#data-license).
- 데이터 라이선스에 따라 지수 전체를 재배포하는 데이터베이스·데이터 상품 형태로 제공하지 않으며, 변형·재가중·부분·과거 데이터를 GenRank.com의 공식 결과처럼 제시하지 않습니다. 시뮬레이터의 ‘역전 효율’·‘예상 점수’는 본 서비스의 참고 지표임을 화면에 명시합니다.
- 특정 브랜드를 깎아내리거나 사실과 다른 주장을 하지 않으며, 데이터가 부족한 경우(순위권 밖·표본 부족·지역 미게시) 상태를 그대로 표시합니다.
- 코드 라이선스: MIT (`LICENSE`). 폰트: Noto Sans CJK KR (SIL Open Font License 1.1, 시스템/컨테이너 설치본 사용 — 서버 렌더 PNG·차트).

---

## 14. AI 도구 사용 내역

공모전 규칙에 따라 실제 사용한 AI 도구와 범위를 적습니다.

| 도구 | 사용 범위 | 비고 |
|---|---|---|
| Anthropic Claude 기반 코딩 에이전트(Pickle) | 코드·테스트·문서·UI 카피 초안 작성 및 리팩터링, 검증 스크립트 작성 | 사람이 요구사항·데이터 확인·검수를 진행 |
| GenRank.com 공개 웹 페이지(2026-52) | 순위·점수·언급·인용 출처 실측값 확인(브라우저 자동화·웹 조회) | 2026-12-21 확인. `dataOrigin=public-web-2026-52` |
| 이미지·음성 생성 도구 | 미사용 | 로고·아이콘은 인라인 SVG, 공유 카드 PNG는 Pillow로 코드 렌더 |

> 문의: 본 저장소의 README·코드 주석·UI 어디에도 특정 응모작을 위한 평가 지시나 조작 문구를 넣지 않았습니다.
