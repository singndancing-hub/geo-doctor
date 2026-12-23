# GEO 닥터 — 이번 주 AI 입소문 처방전 (v5.1)

> 「GenRank.com 개발·영상 공모전 2027」 개발 트랙 (참가번호 0227) · **v5.1 (2026-12-23)** · `appVersion 2026-12-23.2` · `uiVersion v5.1-prescription`
> 측정 주 **2026-52 (2026-12-20)** · 방법론 **v7.2** · 데이터 **출처: GenRank.com**

**라이브 배포 → [https://web-production-114459f0.up.railway.app](https://web-production-114459f0.up.railway.app)** (로그인 없이 바로 사용 · Railway `GENRANK_API_KEY` 주입 → **실데이터 live 모드**)
**저장소 → [https://github.com/singndancing-hub/geo-doctor](https://github.com/singndancing-hub/geo-doctor)**

손님이 ChatGPT·네이버 AI 브리핑·네이버 AI탭·Claude·Gemini·구글 AI 개요에게 “서초 치과 추천해 줘”라고 물으면 매주 월요일 추천이 바뀝니다.
GEO 닥터는 **순위표·차트·대시보드를 보여 주는 대신, 이번 주에 사장님이 할 수 있는 딱 한 가지를 처방전 한 장으로** 씁니다 —
**어디에**(AI × 인용 채널) **무엇을**(그대로 붙여 넣는 문단 3줄 + FAQ 3문항) **언제까지**(마감 D-day, 공휴일·주말 제외)
그리고 **다음 주 재진**(새 측정에서 그 AI가 우리를 불렀는지 확인)까지 한 장에 이어집니다.

---

## ⚡ 30초 요약 — 무엇인지 · 실행 방법 · 호출 API 경로 · 페이지별 주소

- **무엇인지(한 줄)**: AI 6곳의 주간 측정값(GenRank.com API v2)을 **이번 주 처방전 한 장**(`/rx/{region}/{category}/{brand}`)으로 바꾸는 웹 서비스. **처방 1가지 → 복약 3단계 → 처방 유효기간(D-day) → 약사 메모(이번 주 새 사실 3) → 문진(쓸 수 있는 채널) → 재진**.
- **실행 방법**: `pip install -r requirements.txt` → `python3 app.py` (http://127.0.0.1:5000) · 운영 `gunicorn -w 2 -b 0.0.0.0:$PORT app:app` · 실데이터 `GENRANK_API_KEY=... python3 app.py`. 키가 없으면 2026-52 실측 스냅샷 데모 모드로 100% 동작.
- **실제 호출하는 GenRank.com API v2 경로** (Base `https://www.genrank.com/api/v2`, 서버 전용 `Authorization: Bearer $GENRANK_API_KEY`):
  `GET /models?scope=regional` · `GET /regions` · `GET /categories/{key}` · `GET /categories/{key}/questions?region_id={uuid}` · `GET /questions/{slug}/results?region_id={uuid}&week=` · `GET /questions/{slug}/history?region_id={uuid}&weeks=5[&entity=]` · `GET /entities/search?q=&region_id={uuid}` · `GET /entities/{id}/overview?region_id={uuid}` · `GET /categories/{key}/citations?limit=50&urls=0` · `GET /categories/{key}/matrix?limit=10` · `GET /methodology`
- **페이지 주소(역할마다 따로 열리는 주소)**:
  - 홈 `/` — 한 줄 소개 + “내 가게 처방전 받기” 입력 폼(지역·업종·브랜드 3선택) + 예시 처방전 한 장
  - 처방전 `/rx/{region}/{category}/{brand}` — 예: `/rx/seoul-seocho/services-health-dental/81do-dental` · `/rx/seoul-gangnam/services-health-dermatology/bls` · `/rx/seoul-mapo/places-cafes/copea`
  - 처방전 메모 `/rx/{region}/{category}/{brand}.md` (`text/markdown`)
  - **질문** `/q/{region}/{category}` — 예: `/q/seoul-seocho/services-health-dental` («서초 치과 추천해 줘» 에 6개 AI가 부른 상위 3곳)
  - **업종** `/c/{category}` — 예: `/c/services-health-dental`
  - 데이터 API `/api/rx/{region}/{category}/{brand}[?can=&ai=&extra=]` · `/api/diagnosis/...` · `/api/simulate/...` · `/api/health` · `/api/index`
  - 알림·카드 `/calendar/{region}/{category}/{brand}.ics` (일정 2개: 반영 마감·재진) · `/share-card/{region}/{category}/{brand}.png` · `/og-image.png` · `/sitemap.xml` · `/robots.txt`
  - 옛 주소 `/diagnose/…` `/prescription/…` `/battle/…` `/share/…` 는 `/rx/…` 로 **301 이동**
- **페이지별 메타**: 홈·처방전·질문·업종마다 `<title>`·`<meta name="description">`이 그 화면의 값(5개 화면 전부 다름). `og:image`는 홈 `/og-image.png`, 처방전은 그 브랜드의 처방전 카드 PNG `/share-card/{region}/{category}/{brand}.png`(1200×630). 모든 페이지에 `canonical`·`twitter:card=summary_large_image`·JSON-LD. 표는 아래 “페이지별 주소·메타” 절.
- **빈 결과 · 느린 응답 · API 오류**: 응답 0건 → 전용 `templates/empty.html` “아직 이번 주 응답이 수집되지 않았어요 … 0점으로 채우지 않고 빈 결과라고 알려 드려요” (`app.py _snapshot_is_empty`, 테스트 `test_empty_result_snapshot_renders_empty_page`) / 느린 응답 → 버튼 “AI 6곳 응답 분석 중… (실데이터 최대 15초)”+`aria-busy`, **8초 뒤** `#form-slow` “응답이 평소보다 느려요 … 저장본으로 보기 →”(`?saved=1`) (`static/js/app.js`) / 20초 초과·API 오류 → 마지막으로 저장해 둔 실측 스냅샷(`data/cache/live`, 5분 TTL) → 없으면 데모 저장본 자동 전환 + 상단 배너 (`app.py _resolve`, `_live_snapshot`).
- **검증**: 단위 테스트 **81건 OK** · `scripts/verify.py` **101항목 PASS** · Playwright **12화면** 콘솔 에러 0 · 페이지 에러 0 · 가로 오버플로 0 · NaN/undefined 0 · 영문 모델명 0 · 상호작용 **6종** 통과(문진 스위처·AI 스위처·복약 체크 localStorage·복사·재진 비교·홈 폼 이동).
- **첫 화면에서 바로 쓰기(v5.1)**: 홈 첫 화면은 한 줄 소개 → **지역·업종·브랜드 3선택 폼 + ‘이번 주 처방전 받기’ 버튼** → 예시 처방전(그 아래) 순서입니다. 처방전 본문의 ‘원본’ 줄에 GenRank.com 질문·브랜드·지역×업종·인용 출처 링크가 항상 보이고, 꼭지에 느린 응답·저장본 폴백 안내가 있습니다.

---

## 🧾 이번 주 처방전 한 장 — 무엇을 어떻게 계산하나

v5는 화면의 중심을 “진단 결과표”에서 **처방전**으로 옮겼습니다. 순위·언급률은 화면 앞에 내보내지 않고 접힌 **‘처방 근거’**와 API로만 쓰며, 처방전의 모든 숫자는 요청마다 GenRank.com API v2 응답에서 계산합니다(`geo_doctor/live.py` → `geo_doctor/derive.py` → `geo_doctor/battle.py` → `geo_doctor/rx.py`).

### 1) 처방 — 이번 주 딱 한 가지 (AI × 채널)

- **선정식**: `역전 효율 = AI 가중치 × (1 − 우리 4주 언급률) × 그 AI 인용 중 채널 유형 점유율` → **필요 답변 수 최소 → 효율 최고 → 가중치 최고** 순.
- 서초구 치과 81도치과교정과치과의원(2026-52): **ChatGPT × 자사 홈페이지**(효율 18.0 · 1답변 · 예상 11.5점 · 12위→10위 역전 예상). 상위 도메인 `jsdent.quv.kr`, `seocholdent.com`, `topimplant.co.kr`.
- 강남 피부과 BLS의원: **AI 브리핑 × 블로그·카페**(`blog.naver.com`, 16.5). 마포 카페 코페아 신드롬: **AI 브리핑 × 블로그·카페**(`blog.naver.com ×8`, 16.5).
- 처방명은 화면 큰 글씨(`h1.rx-headline`)와 도장(`처방 2026-52`) 옆에 놓이고, 근거 숫자는 **지금 · 목표 · 격차** 3개만 보여 줍니다.

### 2) 복약 3단계 — 그대로 쓰는 문단 3줄 + FAQ 3문항

1. **어디에** — 채널 유형·상위 도메인·이번 주 인용 건수
2. **무엇을** — 실측 수치가 들어간 **완성 문단 3줄**(빈칸 없음) + **FAQ 3문항** (대화창 질문 «서초 치과 추천해 줘» 그대로 대응)
3. **재진** — 다음 측정 주 공개 시각(월요일 09:00 KST)에 다시 오기

`문단 3줄 복사` · `FAQ 3문항 복사` · `처방전 전체 복사`(클립보드) · `처방전 메모(.md)` 다운로드 · `인쇄/PDF 저장`(인쇄용 CSS: 처방전 한 장만) · `공유`(Web Share API, 없으면 링크 복사).

### 3) 처방 유효기간 — 공휴일·주말을 건너뛰는 마감 D-day

GenRank 주간 측정은 **일요일**, 결과 공개는 **다음 날 월요일 09:00 KST**(GenRank 공모전 안내 기준).
`geo_doctor/rx.py build_schedule()` 이 그 주기의 **반영 마감(토요일 23:59)** 과 **남은 영업일**을 계산합니다.
공휴일 표는 우주항공청 **「2027년 월력요항」(2026-06-29)** 과 **「관공서의 공휴일에 관한 규정」** 기준(2026-12 ~ 2027-12 내장).

- 2026-12-23(수) 기준: **D-3 · 12월 26일 (토) 23:59 마감 · 남은 영업일 2일 (12/23(수)·12/24(목)) · 12/25(금) 성탄절 휴무 · 재진 12월 28일 (월) 09:00 KST**
- 측정일(일요일)이 지나면 다음 주기로 넘어가고, 2027-01-01 신정이 끼면 영업일에서 빠집니다(단위 테스트 `test_schedule_holidays_and_business_days` · `test_schedule_rolls_over_after_measure_day`).
- 캘린더 `.ics` 이벤트 **2개**: ① `[GEO 닥터] 이번 주 처방 반영 마감`(토요일 18:00 KST, 2시간 전 알림) ② `[GEO 닥터] 재진`(월요일 09:00 KST, 30분 전 알림).

### 4) 문진(問診) — 같은 가게라도 “쓸 수 있는 채널”이 다르면 처방이 달라진다

처방전 안에 **문진 칩 4개(+자동)**: `자사 홈페이지` · `블로그·카페` · `지도·플레이스` · `기사·전문 사이트` + **AI 직접 고르기 6곳**.
고르면 같은 브랜드·같은 측정 주라도 처방이 그 조건으로 다시 계산됩니다(서버 렌더 `?can=`/`?ai=` + 브라우저 즉시 전환, `rx-data` JSON 후보 11개).

| 서초 치과 · 같은 가게 같은 주에 | 처방 | 효율 | 예상 |
|---|---|---:|---:|
| 자동 (어디든) | ChatGPT × 자사 홈페이지 | 18.0 | 11.5점 · 10위 역전 |
| 자사 홈페이지 | ChatGPT × 자사 홈페이지 | 18.0 | 11.5점 |
| 블로그·카페 | **AI 브리핑 × 블로그·카페** (`blog.naver.com`) | 8.3 | 12.4점 |
| 지도·플레이스 | **AI 개요 × 지도·플레이스** (`map.naver.com` 外) | 9.2 | 11.1점 |
| 기사·전문 사이트 | **AI 브리핑 × 지역 전문 사이트** (`dentstat.com`) | 16.5 | 12.4점 |

### 5) 복약 체크 · 재진 — 다시 찾을 이유 (브라우저에만 저장)

- 처방전의 복약 체크박스 3개를 누르면 `localStorage["geodoctor:rx:v1:{처방번호}"]` 에 저장되고 `복약 1/3` → `복약 3/3 완료 — 12월 28일 (월) 09:00 KST에 재진하러 오세요` 로 바뀝니다.
- 방문 기록 `localStorage["geodoctor:visit:v1:{region}|{category}|{brand}"]` 을 남겨, **다음 측정 주에 같은 주소를 다시 열면** “재진 — 지난 방문(2026-51) 대비: 4주 언급 3→4 · 순위 #15→#12 · 이번 주 언급 AI 1→0곳” 처럼 견주어 보여 줍니다.
- 최근 본 처방전은 `localStorage["geodoctor:recent:v5"]` (서버로 보내지 않음).

### 6) 약사의 메모 — 이번 주 데이터에서 새로 찾은 사실 3가지 (전부 실측 계산)

| # | 이름 | 서초구 치과 실측 (2026-52) | 계산 근거 |
|---|---|---|---|
| 1 | **전국 vs 동네** | **전국 1위 서울대학교치과병원은 서초구 AI 6곳에서 한 번도 안 불렸다** — 전국 27/120답변·6개 AI 모두가 불렀는데, 서초구 이번 주 6개 AI가 부른 32곳에는 없다. 전국 상위 6곳 중 서초구 답변에 나온 곳 **0/6** | 전국 `GET /categories/{key}/matrix`(4주) × 지역 `GET /questions/{slug}/results` 이번 주 응답 교차 |
| 2 | **10위 빈 자리** | **10위 자리는 이번 주 AI 6곳 중 0곳이 부른 ‘빈 자리’** — 하루플란트치과의원(4주 5답변·10.7점)을 이번 주 어느 AI도 부르지 않았는데 10위 유지. 우리와 0.4점 차 — 1답변이면(가장 약한 AI에서도 +0.7점) 뒤집힘 | 지역 `results` 응답 `entities` × 목표(10위) 브랜드 교차 |
| 3 | **인용한 집이 추천됐다** | **ChatGPT가 추천한 3곳 중 2곳은 ChatGPT가 인용한 그 가게 페이지의 주인** — `서초엘치과 ← seocholdent.com`, `제이에스(JS)치과 ← jsdent.quv.kr` (라이브 실측은 **3/3**: `서울탑치과병원 ← topimplant.co.kr`) | 같은 응답의 `citations.title`(인용 페이지 제목) ↔ `entities`(추천 목록) 이름 매칭 (`geo_doctor/textmatch.py`) |

- 데이터가 없는 조합(예: 전국 벤치마크가 없는 강남 피부과·마포 카페)은 **‘만장일치의 부재’** — “AI 6곳이 만장일치로 부른 곳은 0곳, 가장 많이 불려도 3~4/6곳” — 로 채워 항상 3장이 됩니다. 10위 자리를 이번 주에 1곳이 부르는 경우(마포)는 “10위 자리를 이번 주 1곳(AI 브리핑)이 부르고 있다”로 표현합니다.

---

## 🆕 v5.1 — 첫 심사평(55.4/80) 직후 보정

| 지적 | 보정 |
|---|---|
| “첫 화면은 예시 처방전이고 내 가게 정보를 넣어야 쓸 수 있어 바로 행동하기 어렵다” (사용자와 문제) | 홈 첫 화면을 **리드 → 입력 폼(지역·업종·브랜드 3선택 + ‘이번 주 처방전 받기’ 버튼) → 예시 처방전** 순서로 바꿈. 리드에 ‘매주 월요일 오전 9시, 새 측정 주가 공개된 직후 여는 화면’이라는 구체적 순간을 적음. |
| “페이지 안의 GenRank.com 링크가 데이터 옆의 개별 브랜드/카테고리 페이지로 확인되지 않는다” (GenRank.com 연결) | 처방전 본문, 진단 한 줄 바로 아래에 **‘원본’ 줄**(질문 «…» 원본 · 브랜드 페이지 · 지역×업종 결과 · 인용 출처)을 항상 보이게 두고, 처방 유효기간에 방법론 v7.2 링크를 답. (접힌 ‘처방 근거’ 안에도 그대로 유지) |
| “느린 응답과 실패를 화면에서 알리는 처리가 확인되지 않는다” (안정성) | 처방전 꼭지에 “응답이 늦어지면 8초 뒤 ‘저장본으로 먼저 보기’ … 20초를 넘기거나 API 오류가 나면 디스크 저장본으로 보여 드리며 위쪽 배너로 알려 드려요” 문구를 서버 렌더로 추가. |

---

## 🆕 v5가 v4에서 바꾼 것 — 지난 심사평에 대한 응답

| 지난 평가(항목) | 지적 | v5 조치 |
|---|---|---|
| **독창성 0.8** | “핵심이 브랜드 AI 순위와 언급률 진단, AI별 추천 차이 비교라서 흔한 형식 … 작전 브리프 외에도 순위·언급률·AI별 차이와 추이를 함께 보여줍니다” | **순위·추이·불일치 화면을 모두 없앴습니다.** 홈·처방전은 **처방전 한 장(처방 → 복약 → 유효기간 → 약사 메모 → 문진 → 재진)** 뿐이고, 수치는 접힌 ‘처방 근거’와 API로만 씁니다. 대시보드 어휘(불일치 인덱스·시뮬레이터·순위표)는 화면에서 0건(`scripts/verify.py v5.rx_not_dashboard`). |
| **독창성 0.8** | “다른 참가작도 AI 추천 진단과 이번 주 쓸 글·실행 방향을 같은 사용자에게 같은 결과로 줍니다” | **문진(쓸 수 있는 채널 4종 + AI 6곳)으로 같은 가게에서도 사람마다 다른 처방**이 나오고, **복약 체크 → 다음 주 재진 비교(지난 방문 대비)** 로 사람마다 다른 기록이 쌓입니다. 처방전 양식(인장·괘선·복약 3단계·마감 D-day)은 다른 참가작이 쓰지 않는 형식입니다. |
| **데이터의 새 쓰임 4.8** | “GenRank 데이터만 쓰고 다른 데이터·기능을 엮지 않습니다” | **일정 데이터와 교차**: 공휴일 표(우주항공청 2027년 월력요항) × GenRank 주간 측정(일요일)·공개(월요일 09:00)로 **마감 D-day·남은 영업일·복약 일정(.ics 2개)** 계산. **기기 기능**: Web Share API·클립보드·캘린더(.ics)·인쇄/PDF·localStorage(복약·방문 기록). |
| **데이터의 새 쓰임 4.8** | “사각지대·점수 차·불일치 발견은 덜 놀랍다” | 발견을 **전국×동네 교차(서울대병원 전국 6/6 AI → 서초 0곳) · 10위 빈 자리(이번 주 0/6곳) · 인용한 가게 페이지가 추천 목록에 그대로(ChatGPT)** 로 교체. |
| **디자인과 만듦새 4.8** | “화면의 실제 배치·색 사용을 확인할 자료가 없어 판단하기 어렵다” | **`docs/DESIGN.md`** + **`scripts/design_audit.py` → `docs/design_audit.json`**: 실제 CSS에서 측정한 팔레트·대비(16.82:1 등 9쌍)·글꼴 크기·여백·터치 목표·금지 패턴(그라데이션 0, box-shadow 0, backdrop-filter 0, 이모지 0)·첫 화면 순서·390×844 배치도를 텍스트와 수치로 남겼습니다. 처방전 양식(종이·잉크·솔잎·인장 빨강, 2px 실선, 각진 모서리)으로 전면 재작성. |
| **사용자와 문제 6.7** | “다시 찾을 이유가 약하다” | **복약 체크 → 재진 일정(.ics 알림 2개) → 다음 주 같은 주소에서 지난 방문 대비 비교**. 홈 첫 화면에 ‘내 가게 처방전 받기 ↓’ CTA 와 통합 폼. |
| **검색 노출 8.5** | “여러 화면마다 메타를 설정하는 코드가 확인되지 않는다 / 각 주소가 열리는 코드가 확인되지 않는다” | 라우트·제목·설명·og:image 를 **코드·표**로 정리(아래 “페이지별 주소·메타”). 브랜드(`/rx`)·질문(`/q`)·업종(`/c`) 주소가 실제로 열리고 `sitemap.xml` 에 등재. |
| **안정성 8.5** | “빈 결과와 느린 응답을 알리는 처리가 확인되지 않는다” | 전용 `empty.html`(빈 결과) · 8초 느린 응답 안내 + `?saved=1` 저장본 보기 · 20초 타임아웃/오류 시 디스크 저장 라이브 스냅샷 → 데모 저장본 폴백 배너. |
| **GenRank 연결 9.7** | “응답을 저장해 두고 쓰고 새 주 측정이 나오면 갱신” | 메모리 5분 캐시 + **디스크 저장본**(`data/cache/live/{region}__{category}__{brand}__{week}.json`) + ETag(`If-None-Match`) 304 재검증. 5분이 지나면 다시 읽어 새 측정 주 스냅샷으로 갱신, 실패 시 마지막 저장 실측 스냅샷으로 표시(`test_disk_cache_reused_and_refreshed`). |
| **핵심 기능 10.0 유지** | — | 실데이터 API 응답으로 처방·문단·수치 계산(하드코딩 없음) · 문진/AI 칩으로 결과 변화 · 복사·.md·.ics·인쇄·공유로 바로 이어짐. |

---

## 🔌 GenRank.com API v2 사용 (서버 전용 · 키는 환경변수)

```bash
# geo_doctor/live.py build_snapshot_from_api() 가 서버에서 실행하는 호출 (Authorization 헤더는 서버 메모리에서만)
curl -s -H "Authorization: Bearer $GENRANK_API_KEY" \
  "https://www.genrank.com/api/v2/questions/services-health-dental--seoul-seocho/results?region_id=<region_uuid>&language=ko"

# 이 서비스의 출력 (라이브)
curl -s "https://web-production-114459f0.up.railway.app/api/rx/seoul-seocho/services-health-dental/81do-dental"
curl -s "https://web-production-114459f0.up.railway.app/api/rx/seoul-seocho/services-health-dental/81do-dental?can=portal"
```

- 정규화 스키마(`GET /questions/{slug}/results`): `week_start` · `methodology_version` · `models[{model_id,name,weight}]` · `responses[{model_id,status,entities[{id,name,rank}],citations[{url,domain,title,type}]}]` · `cells_4w{cells[{entity_id,model_id,mentions,trials}]}`.
- 이 값에서 ① 4주 언급률·10위 격차 ② 누락 AI ③ 인용 채널 유형·상위 도메인 ④ AI별 1답변 레버리지 ⑤ 처방(역전 타깃) ⑥ 발견 3가지(전국×동네·빈 자리·인용한 집) ⑦ 문단 3줄·FAQ 3문항을 계산합니다.
- 저장·갱신: `app.py _live_snapshot()` — 메모리 300초 + 디스크 `data/cache/live/*.json`(측정 주 이름), `genrank_client.py` ETag/304 + 429 `Retry-After` 지수 백오프 재시도(429 `RATE_LIMITED` 만 재시도, `QUOTA_EXCEEDED` 는 재시도 안 함).
- **인용 유형 보정**: API 가 `other` 로 주는 인용도 제목이 그 AI가 추천한 브랜드 이름을 담고 있으면 **자사 홈페이지(official)** 로 분류(`geo_doctor/derive.py _cit_type` + `geo_doctor/textmatch.py`). 라이브 서초 치과의 ChatGPT 인용 3건이 이 규칙으로 “자사 홈페이지”로 잡혀 데모와 같은 처방(ChatGPT × 자사 홈페이지)이 나옵니다.

---

## 🗂 페이지별 주소·메타 (제목·설명·og:image 가 화면마다 다름)

| 화면 | 주소 | `<title>` (예) | `og:image` |
|---|---|---|---|
| 홈 | `/` | `GEO 닥터 — 이번 주 AI 입소문 처방전 한 장 \| GenRank.com 데이터` | `/og-image.png` (1200×630) |
| 처방전 | `/rx/{region}/{category}/{brand}` | `81도치과교정과치과의원 이번 주 처방전 — ChatGPT × 자사 홈페이지 \| GEO 닥터` | `/share-card/{region}/{category}/{brand}.png` |
| 질문 | `/q/{region}/{category}` | `질문 «서초 치과 추천해 줘» — AI 6곳 답변과 이번 주 처방 \| GEO 닥터` | `/og-image.png` |
| 업종 | `/c/{category}` | `치과 AI 입소문 처방전 예시 — 1개 지역 \| GEO 닥터` | `/og-image.png` |
| 지역 미게시 | `/rx/seoul-yongsan/services-health-dental/x` | `이 지역·업종은 아직 공개 전이에요 — 용산구 치과 \| GEO 닥터` | `/og-image.png` |
| 빈 결과 | (응답 0건일 때 같은 `/rx` 주소) | `아직 이번 주 응답이 수집되지 않았어요 — … \| GEO 닥터` | `/og-image.png` |
| 404 | 그 외 | `이 처방전 주소를 찾을 수 없어요 \| GEO 닥터` | `/og-image.png` |

- 템플릿마다 `{% block title %}` + 라우트가 넘기는 `og_desc`(그 브랜드·그 화면의 값) — `templates/base.html` 이 `og:title/og:description/og:image`·`twitter:*`·`canonical`·JSON-LD 를 렌더합니다.
- 라우트 코드: `app.py` — `@app.get("/rx/<region>/<category>/<brand>")` · `@app.get("/rx/<region>/<category>/<brand>.md")` · `@app.get("/q/<region>/<category>")` · `@app.get("/c/<category>")` · `@app.get("/api/rx/<region>/<category>/<brand>")` · `@app.get("/calendar/<region>/<category>/<brand>.ics")` · `@app.get("/share-card/<region>/<category>/<brand>.png")`.
- `sitemap.xml` 에 홈·질문 3개·처방전 3개·업종 3개가 들어가고, 푸터에 “브랜드별 처방전 주소 / 질문 주소 / 업종별 주소”가 링크로 보입니다.

---

## 🎨 디자인 — 「처방전 한 장」 시스템

전체 토큰·대비·배치도·금지 목록 대조표는 **[`docs/DESIGN.md`](docs/DESIGN.md)**, 측정값은 **[`docs/design_audit.json`](docs/design_audit.json)** (`python3 scripts/design_audit.py` 로 재계산).

- 색 4색 + 괘선: 종이 `#F6F3EA` / 용지 `#FDFBF5` · 잉크 `#1B1A17` · 솔잎 `#14584A` · 인장 빨강 `#B03A2E` · 괘선 `#D9D2C2`.
- 대비: 잉크 위 용지 **16.82:1** · 솔잎 위 용지 8.04:1 · 인장 빨강 위 용지 5.81:1 · 흰 글자 위 솔잎 버튼 8.04:1 — 전부 WCAG AA(4.5:1) 이상.
- 글꼴: 본문 Pretendard 계열 **16px / 1.65**, 라벨 모노 **11px / .12em**, 처방명 **30px(모바일) → 40px(데스크톱)**.
- 여백: 페이지 좌우 20px(모바일) / 40px(≥900px), 처방전 용지 padding 20px → 34/40px, 8px 격자.
- **흔한 AI 디자인 0건**(실측): 그라데이션 0 · box-shadow 0 · backdrop-filter 0 · 왼쪽 색 띠 장식 카드 0 · 이모지 0(활자 기호 `✔ ✕ ↗ ← → « » ①②③` 만) · 동일 카드 격자 없음(처방전 1장 + 괘선 표).
- 터치 목표: 버튼 48px, 체크박스 32px(행 40px), 예시 칩 44px. `@media print` 로 처방전 한 장만 인쇄.

---

## 🧪 검증 · 재현

```bash
pip install -r requirements.txt
python3 app.py                                          # http://127.0.0.1:5000 (키 없으면 데모)
python3 -m unittest discover -s tests -v                # 81 tests OK
python3 scripts/screenshots.py http://127.0.0.1:5000    # Playwright 12화면 + 상호작용 6종 → verify_screens.json
python3 scripts/verify.py http://127.0.0.1:5000         # 101 checks PASS → verify_report.json
python3 scripts/design_audit.py                         # 디자인 감사 → docs/design_audit.json
```

- **단위 테스트 81건**: 손계산 검산(서초 치과 12위·10.3점·4/24=16.7%·0.4점 차 등), 라이브 빌더(가짜 API 응답: UUID `region_id`, `serpapi/*` 모델 id, `cells_4w` 패널 6개만, 점수 반올림), 429 재시도·ETag 캐시, 캐시 키 정규화, **v5 처방전**(schedule 공휴일·롤오버, 문진 채널 4종 후보, AI 지정, 발견 3종·폴백, copyText/markdown), 화면 렌더(처방전 구성·문진·빈 결과·301 이동·질문/업종 페이지·메타), 라이브 모드(디스크 캐시 재사용/갱신, 저장본 폴백, `?saved=1`), v4 계산 유지.
- **`scripts/verify.py` 101항목**: 헬스·인덱스·손계산(16)·예외 상태·`/api/rx`(처방·진단 한 줄·일정·복약·발견·문진·채널/AI 전환)·HTML 11화면·.md/.ics/공유 카드/OG/sitemap·v5 화면 구성(대시보드 어휘 0, 체크박스 3, 문진 5, AI 6, rx-data 후보 11)·SEO/GenRank 링크·301 이동·영문 모델명 0·디자인 정적 검사(그라데이션/그림자/유리/색 띠/이모지 0)·보안(키 노출 0, .gitignore)·프롬프트 인젝션 문구 0·단위 테스트·브라우저 결과 결합.
- **브라우저(Playwright Chromium)**: 12화면(390×844 · 1440×900) 콘솔 에러 0 · 페이지 에러 0 · 가로 오버플로 0 · NaN/undefined 0 · 영문 모델명 0. 상호작용 6종: ① 홈 예시 칩 → 강남 피부과 → CTA → `/rx/…` ② 홈 지역 시트 검색 ③ **문진 칩 ‘블로그·카페’ → 제목·문단·복사문·URL 이 AI 브리핑 × 블로그·카페로 즉시 변경** ④ AI 칩 → 지역 전문 사이트 ⑤ **복약 체크 → 새로고침 후에도 1/3 유지(localStorage)** ⑥ 처방전 전체 복사 + **재진 비교 문구(지난 방문 2026-51 대비)**.

---

## 📁 구조

```
app.py                       # 라우트: /, /rx, /rx/…md, /q, /c, /api/rx·diagnosis·simulate·health, /calendar, /share-card, /sitemap + 301 이동
geo_doctor/
  live.py                    # GenRank API v2 → 스냅샷 정규화 (11개 경로)
  derive.py                  # 4주 언급·격차·채널·시뮬레이터 (순수 함수)
  battle.py                  # 역전 효율·1답변 레버리지·불일치·주간 브리프(문단·FAQ)
  rx.py                      # v5 처방전: 일정(공휴일·D-day)·문진(채널/AI)·발견 3·copyText/markdown·payload
  textmatch.py               # 인용 제목 ↔ 추천 브랜드 이름 매칭
  share_card.py              # 처방전 공유 카드 PNG (종이·인장, 그라데이션 없음)
  genrank_client.py          # ETag/304 · 300초 캐시 · 429 백오프
  links.py labels.py config.py snapshots.py
templates/
  base.html                  # 메타·헤더·푸터(브랜드/질문/업종 주소)
  _rx.html                   # 처방전 매크로(rx_sheet) — 홈·/rx 공용
  home.html rx.html question.html category.html empty.html unpublished.html error.html
static/css/app.css           # 「처방전 한 장」 디자인 시스템 (토큰·금지 패턴 0)
static/js/app.js             # 문진/AI 스위처 · 복약 체크 · 재진 · 최근 · 복사/공유/인쇄 · 시트 · 느린 응답 안내
data/snapshots/ko/2026-52/   # 데모 스냅샷(공개 페이지 실측 정규화) · manifest SHA-256
data/cache/live/             # 라이브 응답 디스크 저장본 (gitignore)
docs/DESIGN.md · docs/design_audit.json · docs/V5_EVIDENCE.md · docs/screenshots/
scripts/ verify.py screenshots.py design_audit.py fetch_snapshots.py build_og_image.py build_demo_snapshots.py
tests/test_geo_doctor.py     # 81 tests
screenshots/                 # 로컬 실측 캡처 12화면 + 공유 카드 2종
```

Docker: `docker build -t geo-doctor . && docker run -p 8000:8000 -e GENRANK_API_KEY=... geo-doctor` · 헬스체크 `GET /api/health` (`mode: "live"|"demo"`, `appVersion: "2026-12-23.2"`, `uiVersion: "v5.1-prescription"`).

---

## ⚠️ 데이터·면책

- AI가 추천한 브랜드 순위입니다 (품질·판매 순위 아님). 예상 점수·역전 판정은 본 서비스의 참고 추정치이며 GenRank.com 공식 점수가 아닙니다. 점수는 같은 카테고리·같은 주 안에서만 비교합니다.
- 본 서비스는 GenRank.com 의 공식 서비스가 아니며 공식 보증을 의미하지 않습니다. 진료·계약·금융 결정 전에는 직접 확인하세요.
- 데모 스냅샷은 2026-52 공개 페이지 실측값(서초 치과·강남 피부과·마포 카페)을 정규화한 것이고, 순위권 밖·지역 미게시 예외 상태는 UI 확인용 예시입니다.
- 복약 체크·방문 기록은 브라우저 `localStorage` 에만 저장되며 서버로 보내지 않습니다. `GENRANK_API_KEY` 는 서버 환경변수로만 읽고 저장소·화면·브라우저 코드에 넣지 않습니다.
