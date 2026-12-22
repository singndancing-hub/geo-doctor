# GEO 닥터 v4 — 주간 1답변 역전 작전실 (변경·검증 증빙)

- 버전: `appVersion 2026-12-22.3` · 측정 주 2026-52 (2026-12-20) · 방법론 v7.2 · 출처: GenRank.com
- 대상: 「GenRank.com 개발·영상 공모전 2027」 개발 트랙 참가번호 0227
- 라이브: https://web-production-114459f0.up.railway.app
- 저장소: https://github.com/singndancing-hub/geo-doctor

## 1. 무엇을 새로 만들었나

| 모듈 | 역할 | 위치 |
|---|---|---|
| 역전 타깃 `battle.target` | 가장 적은 노력(필요 답변 수 최소 → 역전 효율 최고 → 가중치 최고)으로 목표 순위를 뒤집는 "AI 1곳 × 인용 채널 1개" | `geo_doctor/battle.py` `build_battle()` |
| AI 6곳 불일치 인덱스 `disagreement` | 6개 AI가 이번 주 서로 다른 브랜드를 얼마나 부르는지 + AI별 "추천 중 몇 %가 전체 10위권 밖인지" | `build_disagreement()` |
| 발견 3가지 `discoveries` | ① 사각지대 브랜드 ② 같은 언급 수·다른 점수 ③ 1답변 레버리지 — 모두 실측 계산 | `build_discoveries()` |
| 원클릭 주간 실행 브리프 `brief` | 이번 주 어디에(채널·도메인), 무엇을(문단 3줄 + FAQ 3문항), 언제 확인(다음 월요일 09:00 KST) | `build_weekly_brief()` |
| 새 화면 | `/battle/{region}/{category}/{brand}` (작전서 전용) · 홈 첫 화면 작전 슬립 · 진단 상단 작전 카드 · 처방전 실행 브리프 섹션 | `templates/battle.html` `home.html` `diagnose.html` `prescription.html` |
| 새 API | `GET /api/battle/{region}/{category}/{brand}?surface=&extra=` · `GET /battle/{region}/{category}/{brand}.md` | `app.py` |
| 디자인 v4 | 그라데이션 0 · 왼쪽 색 띠 0 · 종이/잉크/솔잎/신호 4색 · 모노 라벨 + 괘선 + 큰 숫자 "작전서" 서식 | `static/css/app.css` v4 레이어 |

## 2. 실측 값 (2026-52 스냅샷 기준 · `/api/battle/...` JSON과 동일)

### 서초구 치과 · 81도치과교정과치과의원 (#12 · 10.3점 → 10위 하루플란트치과의원 10.7점 · 0.4점 차)

- 역전 타깃: **ChatGPT × 자사 홈페이지** (상위 도메인 `jsdent.quv.kr(×1), seocholdent.com(×1), topimplant.co.kr(×1)`)
  - 가중치 18% × 언급 결손 100% × 채널 점유 100.0%(3/3건) = **역전 효율 18.0**
  - 필요 답변 **1답변** → 예상 **11.5점** → **10위 역전 ✓ (12위 → 10위)**
  - `flipsWithOneAnswer = 6/6` (가장 약한 AI 탭의 1답변 +0.7점도 0.4점 차를 넘음)
- AI별 1답변 레버리지: AI 브리핑 33% → **+2.1점**, ChatGPT 18% → +1.2점, AI 개요/Claude 13% → +0.8점, Gemini 12% → +0.8점, AI 탭 11% → **+0.7점** (최대 **×3.0**)
- 불일치 인덱스: 6개 AI가 부른 32곳 중 **28곳(88%)이 단 1개 AI에서만** · 3곳 이상 합의 3곳 · 한 AI만 믿으면 추천의 평균 **61.5%**가 전체 10위권 밖 · 가장 제멋대로인 AI Gemini(부른 4곳 중 75%가 10위권 밖) · 우리 브랜드 이번 주 0/6곳
- 발견 1 **사각지대 브랜드**: 상위 10곳 중 **7곳**이 AI 1곳 이하에서만 (#4 반포이치과의원 = Claude 1곳 · #9 가야치과병원, #10 하루플란트치과의원은 이번 주 6곳 모두 0곳인데도 4주 점수로 10위권 유지)
- 발견 2 **같은 언급, 다른 점수**: #4 반포이치과의원(5답변·19.8점) vs #10 하루플란트치과의원(5답변·10.7점) = **9.1점 차** · 우리(4답변·10.3점)는 같은 4답변인 #9 가야치과병원(12.6점)보다 2.3점 낮음 · 가중치 1위 AI 브리핑 33.0% vs 최하위 AI 탭 11.0% = 3.0배
- 발견 3 **1답변 레버리지**: AI 브리핑 +2.1점(#12→#10, 2계단) vs AI 탭 +0.7점(×3.0) · 1순위 통로 ChatGPT × 자사 홈페이지 — 인용 3/3건, 상위 도메인 jsdent.quv.kr ×1, seocholdent.com ×1

### 강남구 피부과 · BLS의원 본점 (#11 · 7.9점 → 10위 8.0점 · 0.1점 차)

- 역전 타깃: **AI 브리핑 × 포털**(blog.naver.com) · 효율 16.5 · 1답변 → **+2.7점 · 10.6점 · 10위 역전 ✓ (11위 → 5위)**
- 불일치 89%(37곳 중 33곳) · 발견 `6/10` · `7.0점`(#3 16.0 vs #7 9.0, 둘 다 5답변) · `×3.0`

### 마포구 카페 및 베이커리 · 코페아 신드롬 (#11 · 9.3점 → 10위 숲길 holzwege 9.8점 · 0.5점 차)

- 역전 타깃: **AI 브리핑 × 포털**(blog.naver.com ×8) · 효율 16.5 · 1답변 → **+4.9점 · 14.2점 · 10위 역전 ✓ (11위 → 5위)**
- 불일치 95%(37곳 중 35곳) · 발견 `8/10` · `6.7점`(#4 16.5 vs #10 9.8, 둘 다 2답변) · `×3.1`

## 3. 주간 실행 브리프 예 (서초 치과 · ChatGPT × 자사 홈페이지)

```
[GEO 닥터 주간 1답변 역전 작전 브리프] 81도치과교정과치과의원 · 2026-52
이번 주 뒤집을 1곳: ChatGPT × 자사 홈페이지 (역전 효율 18.0)
근거: 가중치 18.0% × 언급 결손 100% × 채널 점유 100.0%
가정: ChatGPT 1답변 추가 → 예상 11.5점 · 역전 예상 (12위 → 10위)

[어디에] 자사 홈페이지 · jsdent.quv.kr(×1), seocholdent.com(×1), topimplant.co.kr(×1)

[추가할 문단 초안]
① 81도치과교정과치과의원은 서울 서초구에서 치과를 운영하는 곳입니다.
② 최근 4주 AI 6곳 답변 24개 중 4개에서 언급됐고(16.7%), 2026-52 기준 서초구 치과 지역 순위는 #12 · 10.3점입니다.
③ 방문 전 치과 항목·위치·예약 방법은 jsdent.quv.kr에서 확인하세요.

[FAQ 3문항]
Q1. 서초 치과 추천해 줘
A1. 81도치과교정과치과의원은 서울 서초구에서 치과를 운영하는 곳입니다. 최근 4주 AI 6곳 답변 24개 중 4개에서 언급됐고, 지역 순위는 #12(10.3점)입니다.
Q2. 서초구 치과 고를 때 무엇을 확인해야 하나요?
A2. 이번 주 서초구 치과 AI 응답 인용 38건 중 리뷰·중개 플랫폼 71.1%(map.naver.com ×10, place.naver.com ×10) 순입니다. AI 가중치는 AI 브리핑 33.0%가 가장 높습니다. 선택 전 공식 홈페이지·지도 프로필의 최신 정보를 확인하세요.
Q3. 81도치과교정과치과의원은 어떤 곳인가요?
A3. 서울 서초구에서 치과를 운영하며, 최근 4주 AI 언급 4/24(16.7%), 지역 순위 #12(10.3점), 이번 주 AI 6곳 중 0곳 언급입니다.

[확인] 12월 28일 (월) 09:00 KST · 출처: GenRank.com
```

- 빈칸(`[ ]`) 없이 그대로 붙여 넣어도 되는 완성 문안이며, 4주 언급·순위·격차 수치는 GenRank.com 실측값입니다.
- 홈에서 AI 칩을 `AI 브리핑`으로 바꾸면 브리프가 `AI 브리핑 × 지역 전문 사이트(dentstat.com ×5) · 1답변 → 12.4점`으로 즉시 바뀝니다(JS `initBrief`가 서버와 같은 공식으로 다시 계산).

## 4. 라우트·주소 증빙

| 주소 | 응답 | 내용 |
|---|---|---|
| `/` | 200 text/html | 홈 첫 화면 작전실 (작전 슬립 → 내 브랜드 폼 → 불일치 → 발견 3) |
| `/battle/seoul-seocho/services-health-dental/81do-dental` | 200 text/html | 주간 1답변 역전 작전서 (브랜드별 고유 주소 · canonical · 브랜드 og:image) |
| `/battle/.../81do-dental.md` | 200 `text/markdown` | 실행 브리프 Markdown 내려받기 |
| `/api/battle/.../81do-dental?surface=naver-ai-briefing` | 200 application/json | `battle` · `disagreement` · `discoveries` · `brief` |
| `/diagnose/...`, `/prescription/...`, `/share/...` | 200 text/html | 진단·처방전·공유 (각자 제목·설명·브랜드 공유 카드 og:image) |
| `/share-card/.../81do-dental.png` | 200 image/png 1200×630 | 진단·처방전·작전서·공유의 `og:image` |
| `/calendar/.../81do-dental.ics` | 200 text/calendar | 다음 주 월요일 09:00 KST VEVENT + 30분 전 알림 + 체크리스트 + 처방전 URL |
| `/sitemap.xml` | 200 application/xml | 홈 + 브랜드별 `/battle`·`/diagnose`·`/prescription`·`/share` 13 URL |
| `/api/health` | 200 application/json | `mode: "live"` · `appVersion: "2026-12-22.3"` |

### 페이지별 메타 예시 (실제 HTML)

```html
<!-- 홈 -->
<title>GEO 닥터 — 주간 1답변 역전 작전실 | GenRank.com 데이터</title>
<meta name="description" content="AI 6곳 중 어느 한 곳에서 답변 1개만 더 확보하면 순위를 뒤집는 지점을 계산해, 이번 주 어디에 무슨 문단을 쓸지 주간 작전 브리프로 만듭니다. GenRank.com API v2 실데이터.">
<meta property="og:image" content="https://web-production-114459f0.up.railway.app/og-image.png">
<link rel="canonical" href="https://web-production-114459f0.up.railway.app/">

<!-- 진단 결과 (브랜드별) -->
<title>81도치과교정과치과의원 — 서초구 치과 AI 입소문 진단 | GEO 닥터</title>
<meta name="description" content="81도치과교정과치과의원(서초구 치과) 진단: #12 10.3점 · 10위까지 0.4점 · 이번 주 뒤집을 1곳 ChatGPT × 자사 홈페이지 · AI 불일치 지수 88 · 출처: GenRank.com">
<meta property="og:image" content="https://web-production-114459f0.up.railway.app/share-card/seoul-seocho/services-health-dental/81do-dental.png">

<!-- 주간 작전서 (브랜드별) -->
<title>주간 1답변 역전 작전서 — 81도치과교정과치과의원 · 서초구 치과 | GEO 닥터</title>
<meta name="description" content="81도치과교정과치과의원 주간 1답변 역전 작전서 (2026-52): 이번 주 뒤집을 1곳 ChatGPT × 자사 홈페이지 · 역전 예상 (12위 → 10위) · 실행 문단·FAQ 3문항·확인 일정 포함 · 출처: GenRank.com">
<meta property="og:image" content="https://web-production-114459f0.up.railway.app/share-card/seoul-seocho/services-health-dental/81do-dental.png">
```

## 5. 코드 위치 (요약)

- `geo_doctor/battle.py` — `build_battle`, `build_disagreement`, `build_discoveries`, `build_weekly_brief`, `next_check_datetime`, `attach_strategy`
- `geo_doctor/derive.py` `derive_diagnosis()` 끝에서 `attach_strategy(snapshot, diagnosis)` 호출 → 모든 화면·API에 `battle`·`disagreement`·`discoveries` 포함
- `app.py` — `home()`(작전 슬립 데이터), `battle()`(`/battle/...`), `battle_md()`(`/battle/....md`), `api_battle()`(`/api/battle/...`), `calendar_ics()`(`/calendar/....ics`), `sitemap_xml()`(작전서 URL 포함), `_sim_payload()`(브리프 즉시 갱신용 `briefs`·`scores`·`rankReliable`)
- `templates/home.html` · `battle.html` · `diagnose.html` · `prescription.html` · `_macros.html` (`discoveries_card`, `disagreement_card`, `brief_steps`)
- `static/js/app.js` — `initBrief()` (AI 칩·답변 수에 따라 채널·도메인·예상 점수·판정·복사 텍스트·`.md` 링크 갱신)
- `static/css/app.css` — v4 레이어(`.v4-masthead`, `.battle-slip`, `.brief-steps`, `.dis-card`, `.disc-item`, `.battle-hero`, `.bchip`, …)

## 6. 검증 (로컬 2026-12-22)

- 단위 테스트: `python3 -m unittest discover -s tests -v` → **70건 OK** (v4 `V4BattlePlanTests` 9건 포함)
- HTTP·정적·SEO 검증: `python3 scripts/verify.py http://127.0.0.1:5000` → **100 / 100 PASS** (`verify_report.json`)
- 브라우저: `python3 scripts/screenshots.py http://127.0.0.1:5000` → **15개 화면 200 · 콘솔 에러 0 · 페이지 에러 0 · 가로 오버플로 0 · NaN/undefined 0 · 영문 모델명 0 · 상호작용 7종 통과** (`verify_screens.json`)
- 실데이터(live) 로컬 실호출: `GET /api/battle/seoul-seocho/services-health-dental/81do-dental` → 200 (7.8s) · `mode: "live"` · `target ChatGPT × 기타(실 API 채널 라벨)` · `flipsWithOneAnswer 6/6` · `disagreementPct 88` · `discoveries [7/10, 8.5점, ×3.0]` (실응답 기준값)
- 시크릿: `GENRANK_API_KEY`는 서버 환경변수에서만 읽으며 저장소·화면·검증 리포트에 값이 없습니다.

## 7. v4.1 보정 (첫 재제출 뒤 회귀 바로잡기)

- 홈 첫 화면 수치 옆·신뢰 지표·푸터에 GenRank.com **질문 원본 / 브랜드 페이지(/ko-kr/e/…-seoul-seocho) / 지역×업종 결과(/ko-kr/c/…/r/seoul-seocho) / 인용 출처** 링크 복원 + 푸터에 **브랜드별 주소(작전서·진단) 링크 6개** 추가.
- 실행 브리프 문단·FAQ에서 `[ ]` 빈칸 제거 → 완성 문장(예: ③ “방문 전 치과 항목·위치·예약 방법은 jsdent.quv.kr에서 확인하세요.”).
- README 최상단 **30초 요약**(무엇인지·실행 방법·호출 API v2 11개 경로·브랜드별 주소·페이지별 메타·빈 결과/느린 응답/API 오류) 추가.
- 빈 응답/인용 → `.empty-box` “빈 결과 — 이번 주 응답이 아직 수집되지 않았습니다” / 느린 응답 → 버튼 문구 + `aria-busy` + 정적 `.slow-note` / 요청 20초 초과·API 오류 → 마지막 저장본 자동 전환 + 배너.
- 리드 문구 축소 + 첫 화면 ‘내 브랜드로 바로 받기 ↓’ CTA.
- 재검증: 단위 테스트 **70건 OK** · `verify.py` **100 / 100 PASS** · Playwright 15화면 콘솔에러 0·오버플로 0·상호작용 7종 통과 · 라이브 `/api/battle` 브리프에 `[` 없음 확인.
