# GEO 닥터 v5 — 변경·검증 증빙

- 작성: 2026-12-23 (KST) · `appVersion 2026-12-23.1` · `uiVersion v5-prescription`
- 측정 주 2026-52 (2026-12-20) · 방법론 v7.2 · 출처: GenRank.com

## 1. 한 줄 요약

v4 의 ‘주간 1답변 역전 작전서’(순위·언급률·불일치·추이를 함께 보여 주는 진단 화면)를 버리고,
**「이번 주 처방전 한 장」** — 처방(AI × 채널) → 복약 3단계(문단 3줄 + FAQ 3문항 + 재진)
→ 처방 유효기간(공휴일·주말 뺀 D-day) → 약사 메모(새 사실 3) → 문진(쓸 수 있는 채널) → 복약 체크·재진 —
으로 화면 전체를 다시 썼다.

## 2. 지난 심사평 → v5 조치 → 확인 방법

| 심사평(항목) | v5 조치 | 확인 |
|---|---|---|
| “핵심이 브랜드 AI 순위와 언급률 진단, AI별 추천 차이 비교라서 흔한 형식 … 순위·언급률·추이를 함께 보여줍니다” (독창성) | 순위·추이·불일치·차트 템플릿 전부 삭제(`diagnose/battle/prescription/share/_macros.html` 제거). 홈·처방전은 처방전 한 장만. 수치는 접힌 ‘처방 근거’ + API. | `verify.py v5.rx_not_dashboard` · `v5.rx_components` · `template` 목록 |
| “다른 참가작도 같은 사용자에게 같은 결과” (독창성) | **문진**: 쓸 수 있는 채널(홈페이지·블로그·카페·지도·플레이스·기사·전문 사이트)+AI 6곳 선택 → 같은 브랜드·같은 주에도 처방이 달라짐(서버 `?can=&ai=` + JS 스위처, 후보 11개). **복약 체크 → 다음 주 재진 비교**. | `V5RxTests.test_triage_changes_prescription_for_same_brand` · `browser triage_switch` |
| “GenRank 데이터만 쓰고 다른 데이터·기능을 엮지 않는다” (데이터의 새 쓰임) | 공휴일 표(우주항공청 2027년 월력요항) × GenRank 주간 측정(일요일)·공개(월요일 09:00) → 마감 D-day·남은 영업일·복약 일정 `.ics` 2개. 기기 기능: Web Share · 클립보드 · 캘린더 · 인쇄/PDF · localStorage(복약·방문 기록). | `rx.py build_schedule` · `test_schedule_holidays_and_business_days` · `file.calendar_ics` |
| “사각지대·점수 차·불일치 발견은 덜 놀랍다” (데이터의 새 쓰임) | 새 발견 3: ① 전국 1위 서울대학교치과병원이 서초구 AI 6곳에서 0번(전국 27/120답변·6개 AI) ② 10위 자리는 이번 주 0/6곳이 부른 빈 자리 ③ ChatGPT가 추천한 3곳 중 2곳(라이브 3/3)이 인용한 ‘그 가게 페이지’의 주인. 데이터가 없으면 ‘만장일치의 부재’로 보충. | `test_discoveries_three_new_facts_seocho` · `test_discoveries_fallbacks_other_pairs` |
| “화면 배치·색 사용 확인 자료가 없다” (디자인) | `docs/DESIGN.md` + `scripts/design_audit.py` → `docs/design_audit.json`: 팔레트 14토큰, 대비 9쌍(16.82:1 ~ 5.03:1, 전부 AA), 글자 크기 21종, 본문 16px/1.65, 여백(20→40px), 터치 목표(48px), 금지 패턴 실측(그라데이션 0 · box-shadow 0 · backdrop-filter 0 · 색 띠 카드 0 · 이모지 0), 첫 화면 순서, 390×844 배치도. | `design_audit.py` ok=true |
| “다시 찾을 이유가 약하다” (사용자와 문제) | 복약 체크 3단계(localStorage) → 3/3 완료 안내, 방문 기록 → 다음 주 재진 비교(“지난 방문 2026-51 대비 4주 언급 3→4 · 순위 #15→#12”), `.ics` 알림 2개, 홈 첫 화면 CTA·통합 폼. | `browser rx_med_check` · `rx_revisit` |
| “여러 화면마다 메타 설정 코드·주소가 열리는 코드가 확인되지 않는다” (검색 노출) | 화면별 `title`/`description`/`og:image` 표(README), `/rx` `/q` `/c` `/rx….md` 라우트 + `sitemap.xml` + 푸터 링크. | `seo.page_specific_meta` · `seo.routes_in_code` · `test_brand_category_question_addresses_are_distinct_routes` |
| “빈 결과·느린 응답 처리 확인 안 됨” (안정성) | `templates/empty.html` + `_snapshot_is_empty` · 8초 느린 응답 안내 + `?saved=1` 저장본 보기 · 300초 디스크 저장본 → 데모 폴백 배너. | `test_empty_result_snapshot_renders_empty_page` · `test_saved_query_skips_live_api` · `v5.slow_and_saved_path` |
| “응답을 저장해 두고 새 주 측정이 나오면 갱신” (GenRank 연결) | 메모리 5분 + 디스크 `data/cache/live/*.json`(측정 주 이름) + ETag 304 재검증. 5분 지나면 재호출(새 측정 주 반영), 실패 시 마지막 저장 실측 스냅샷. | `test_disk_cache_reused_and_refreshed` · `test_live_fallback_uses_saved_snapshot_then_demo` |

## 3. 계산 결과 (2026-52 · 2026-12-23 KST 기준)

- 서초구 치과 81도치과교정과치과의원: 처방 **ChatGPT × 자사 홈페이지**(효율 18.0, 1답변, 예상 11.5점, 12→10위) · 마감 12/26(토) 23:59 · 남은 영업일 2일(12/23·12/24, 12/25 성탄절 휴무) · 재진 12/28(월) 09:00 KST.
- 문진 전환: 블로그·카페 → **AI 브리핑 × 블로그·카페**(8.3 · 12.4점) / 지도·플레이스 → **AI 개요 × 지도·플레이스**(9.2 · 11.1점) / 기사·전문 사이트 → **AI 브리핑 × 지역 전문 사이트**(16.5 · 12.4점).
- 라이브 실측(실데이터 API): 같은 처방 ChatGPT × 자사 홈페이지, 발견 통계 `0/10 · 0/6곳 · 3/3`.
- 강남 피부과 BLS: AI 브리핑 × 블로그·카페(16.5) · 마포 카페 코페아: AI 브리핑 × 블로그·카페(16.5, blog.naver.com ×8).

## 4. 검증 결과

| 항목 | 결과 |
|---|---|
| 단위 테스트 | **81건 OK** (`python3 -m unittest discover -s tests -v`) |
| `scripts/verify.py` | **99 / 99 PASS** (`verify_report.json`) |
| 브라우저(Playwright, 로컬) | 12화면(390×844·1440×900) 콘솔 에러 0 · 페이지 에러 0 · 가로 오버플로 0 · NaN/undefined 0 · 영문 모델명 0 · 상호작용 6종 통과 (`verify_screens.json`) |
| 디자인 감사 | `design_audit.py` ok=true — 그라데이션 0 · box-shadow 0 · backdrop-filter 0 · 색 띠 카드 0 · 이모지 0 · 대비 전부 AA |
| 화면 캡처 | `screenshots/` 12화면 + 공유 카드 2종 + 문진 전환 캡처 1장 |
| 라이브(배포 후) | `/api/health` `appVersion 2026-12-23.1` · `mode live` · 실데이터 `/rx/…` 200 · `docs/screenshots/live-*.png` |

## 5. 바뀐 파일

- 신규: `geo_doctor/rx.py`, `geo_doctor/textmatch.py`, `templates/_rx.html`, `templates/rx.html`, `templates/question.html`, `templates/category.html`, `templates/empty.html`, `scripts/design_audit.py`, `docs/DESIGN.md`, `docs/design_audit.json`
- 재작성: `app.py`, `templates/base.html`, `templates/home.html`, `templates/unpublished.html`, `templates/error.html`, `static/css/app.css`, `static/js/app.js`, `geo_doctor/share_card.py`, `scripts/verify.py`, `scripts/screenshots.py`, `tests/test_geo_doctor.py`, `README.md`
- 삭제: `templates/diagnose.html`, `templates/battle.html`, `templates/prescription.html`, `templates/share.html`, `templates/_macros.html`
- 수정: `geo_doctor/battle.py`(`build_weekly_brief(channel_type=)`), `geo_doctor/derive.py`(인용 유형 보정: 제목이 추천 브랜드면 official), `.gitignore`(data/cache)

## 6. v5 1차 제출 결과와 v5.1 보정 (2026-12-23)

- **v5 1차(커밋 `2e1ba20`) = 55.4 / 80** (v4.1 53.8 → +1.6). 항목별: 독창성 0.8 · 데이터의 새 쓰임 **7.5**(4.8→7.5, 홈페이지·일정 교차 6/6 만점) · 사용자와 문제 3.3(6.7→3.3) · 핵심 기능 9.5(10.0→9.5) · 디자인과 만듦새 **7.0**(4.8→7.0) · 검색 노출 **9.5**(8.5→9.5) · GenRank.com 연결 8.3(9.7→8.3) · 안정성 **9.5**(8.5→9.5). 심사위원: Claude 47 · GPT 43 · Gemini 57 · JEV 57 · Drex 57 · Liquid 72.
- 심사평에서 바로 고칠 수 있는 세 가지를 v5.1로 보정:
  1. **사용자와 문제** — “첫 화면은 예시 처방전이고 내 가게 정보를 넣어야 쓸 수 있어 바로 행동하기 어렵다 / 어떤 사장님이 어느 순간 여는지 좁히지 않았다” → 홈 첫 화면 순서를 **리드 → 입력 폼(지역·업종·브랜드 3선택+CTA) → 예시 처방전**으로 바꾸고, 리드에 “서초구 치과·동네 가게 사장이 **매주 월요일 오전 9시, 새 측정 주가 공개된 직후** 여는 화면”이라고 적음.
  2. **GenRank.com 연결** — “데이터 옆의 개별 브랜드/카테고리 페이지 링크가 확인되지 않는다” → 처방전 본문 진단 한 줄 아래에 **‘원본’ 줄**(질문 «…» 원본 · 브랜드 페이지 · 지역×업종 결과 · 인용 출처)을 항상 보이게 두고, 처방 유효기간에 방법론 v7.2 링크 추가(접힌 ‘처방 근거’ 안 링크도 유지).
  3. **안정성** — “느린 응답·실패를 화면에서 알리는 처리가 확인되지 않는다” → 처방전 꼭지에 8초 느린 응답 안내·20초 타임아웃·디스크 저장본 폴백 문구를 서버 렌더로 추가.
- 버전: `appVersion 2026-12-23.2` · `uiVersion v5.1-prescription`. 테스트 81건 OK · verify 101항목 PASS.
