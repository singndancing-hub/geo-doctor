/* GEO 닥터 v5 — 처방전: 문진 스위처 · 복약 체크(localStorage) · 재진(지난 방문 대비) · 복사·공유·인쇄 */
(function () {
  "use strict";

  var toastTimer = null;
  function showToast(msg) {
    var el = document.getElementById("toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.remove("show"); }, 2200);
  }
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function readJSON(id) {
    var el = document.getElementById(id);
    if (!el) return null;
    try { return JSON.parse(el.textContent); } catch (e) { return null; }
  }
  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).then(function () { return true; }).catch(function () { return fallbackCopy(text); });
    }
    return Promise.resolve(fallbackCopy(text));
  }
  function fallbackCopy(text) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      var ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return ok;
    } catch (e) { return false; }
  }

  /* ================= 처방전: 문진 스위처 + 복약 + 재진 ================= */
  var rxRoot = $("[data-rx-root]");
  var rxData = readJSON("rx-data");
  if (rxRoot && rxData && rxData.candidates && rxData.candidates.length) {
    var isExample = rxRoot.getAttribute("data-example") === "1";
    var byKey = {};
    rxData.candidates.forEach(function (c) { byKey[c.key] = c; });
    var state = { key: rxData.key || "auto", ai: null };
    if (state.key && state.key.indexOf("ai:") === 0) { state.ai = state.key.slice(3); }

    function setText(id, val) {
      var el = document.getElementById(id);
      if (el) el.textContent = val == null ? "—" : String(val);
    }
    function fmt1(x) { return (x == null || isNaN(x)) ? "—" : Number(x).toFixed(1); }

    function currentCandidate() {
      if (state.ai && state.key === "auto") return byKey["ai:" + state.ai] || byKey["auto"];
      return byKey[state.key] || byKey["auto"];
    }

    function applyCandidate(c) {
      if (!c) return;
      setText("rx-head-surface", c.headlineMain);
      setText("rx-head-channel", c.headlineChannel);
      setText("rx-dose-channel", c.channelDisplay);
      setText("rx-dose-domain", c.domainList);
      setText("rx-step-channel", c.channelDisplay);
      setText("rx-step-domain", c.mainDomain);
      setText("rx-step-surface", c.surfaceShort);
      setText("rx-step-total", c.channelTotal != null ? c.channelTotal : "—");
      setText("rx-step-count", c.count != null ? c.count : "—");
      setText("rx-step-share", c.sharePct != null ? c.sharePct : "—");
      setText("rx-step-domains", c.domainList);
      var snippet = document.getElementById("rx-snippet");
      if (snippet) snippet.innerHTML = (c.paragraphLines || []).map(function (l) { return "<p>" + esc(l) + "</p>"; }).join("");
      var faq = document.getElementById("rx-faq");
      if (faq) faq.innerHTML = (c.faq || []).map(function (f, i) {
        return '<div class="rx-faq-item"><p class="rx-faq-q">Q' + (i + 1) + ". " + esc(f.q) + '</p><p class="rx-faq-a">A' + (i + 1) + ". " + esc(f.a) + "</p></div>";
      }).join("");
      setText("rx-ev-weight", c.weightPct + "%");
      setText("rx-ev-deficit", c.deficitPct + "%");
      setText("rx-ev-share", c.sharePct + "%");
      setText("rx-ev-eff", c.efficiencyScore);
      var projTxt = "점수 미공개";
      if (c.projectedScore != null) {
        projTxt = c.added + "답변 확보 시 예상 " + fmt1(c.projectedScore) + "점 (목표 " + fmt1(c.targetScore) + "점)" + (c.beatsTarget ? " — 역전 예상" : "");
      }
      setText("rx-ev-proj", projTxt);
      var taP = document.getElementById("rx-paragraph-text");
      if (taP) taP.value = (c.paragraphLines || []).join("\n");
      var taF = document.getElementById("rx-faq-text");
      if (taF) taF.value = c.faqText || "";
      var taC = document.getElementById("rx-copy-text");
      if (taC) taC.value = c.copyText || "";
      $all("[data-rx-key]").forEach(function (b) {
        var on = b.getAttribute("data-rx-key") === (c.key.indexOf("ai:") === 0 ? "auto" : c.key);
        b.classList.toggle("selected", on);
        b.setAttribute("aria-pressed", on ? "true" : "false");
      });
      $all("[data-rx-ai]").forEach(function (b) {
        var on = c.key === "ai:" + b.getAttribute("data-rx-ai");
        b.classList.toggle("selected", on);
        b.setAttribute("aria-pressed", on ? "true" : "false");
      });
      $all("[data-md-link]").forEach(function (a) {
        var base = a.getAttribute("data-md-base") || a.getAttribute("href").split("?")[0];
        var q = "?can=" + encodeURIComponent(c.key.indexOf("ai:") === 0 ? "auto" : c.key);
        if (c.key.indexOf("ai:") === 0) q += "&ai=" + encodeURIComponent(c.key.slice(3));
        a.setAttribute("href", base + q);
      });
      if (!isExample && window.history && window.history.replaceState) {
        var u = new URL(window.location.href);
        if (c.key.indexOf("ai:") === 0) { u.searchParams.set("ai", c.key.slice(3)); u.searchParams.delete("can"); }
        else { u.searchParams.set("can", c.key); u.searchParams.delete("ai"); }
        window.history.replaceState({}, "", u.toString());
      }
    }

    $all("[data-rx-key]").forEach(function (b) {
      b.addEventListener("click", function () {
        state.key = b.getAttribute("data-rx-key");
        state.ai = null;
        applyCandidate(currentCandidate());
        showToast(state.key === "auto" ? "자동 처방으로 되돌렸어요." : "쓸 수 있는 채널로 처방을 다시 계산했어요.");
      });
    });
    $all("[data-rx-ai]").forEach(function (b) {
      b.addEventListener("click", function () {
        var mid = b.getAttribute("data-rx-ai");
        state.ai = (state.ai === mid) ? null : mid;
        state.key = "auto";
        applyCandidate(currentCandidate());
        showToast(state.ai ? "이 AI 기준으로 처방을 다시 계산했어요." : "자동 처방으로 되돌렸어요.");
      });
    });

    /* ---- 복약 체크 (localStorage) ---- */
    var medPrefix = isExample ? "geodoctor:rx:v1:example:" : "geodoctor:rx:v1:";
    var medKey = medPrefix + (rxData.rxNo || "rx");
    var checks = {};
    try { checks = JSON.parse(localStorage.getItem(medKey) || "{}") || {}; } catch (e) { checks = {}; }
    var medButtons = $all("[data-med]");
    var medStatus = document.getElementById("rx-med-status");
    function renderMed() {
      var done = 0;
      medButtons.forEach(function (b) {
        var on = !!checks[b.getAttribute("data-med")];
        if (on) done += 1;
        b.setAttribute("aria-checked", on ? "true" : "false");
        var row = b.closest ? b.closest(".rx-step") : null;
        if (row) row.classList.toggle("is-checked", on);
      });
      if (!medStatus) return;
      if (done === 0) medStatus.textContent = "복약 0/" + medButtons.length + " · 체크는 이 브라우저에만 저장돼요";
      else if (done < medButtons.length) medStatus.textContent = "복약 " + done + "/" + medButtons.length + " · 체크는 이 브라우저에만 저장돼요";
      else medStatus.textContent = "복약 " + done + "/" + medButtons.length + " 완료 — " + (rxData.checkLabel || "다음 측정 공개") + "에 재진하러 오세요";
      medStatus.classList.toggle("is-done", done === medButtons.length && medButtons.length > 0);
    }
    medButtons.forEach(function (b) {
      var id = b.getAttribute("data-med");
      b.addEventListener("click", function () {
        checks[id] = !checks[id];
        try { localStorage.setItem(medKey, JSON.stringify(checks)); } catch (e) { /* 저장소가 막혀도 화면은 동작 */ }
        renderMed();
        showToast(checks[id] ? "복약 체크 — 이 브라우저에 저장했어요." : "체크를 해제했어요.");
      });
    });
    renderMed();

    /* ---- 재진: 지난 방문 대비 ---- */
    var revisit = document.getElementById("rx-revisit");
    var visitKey = "geodoctor:visit:v1:" + (rxData.visitKey || rxData.rxNo || "rx");
    if (!isExample && rxData.baseline) {
      var prev = null;
      try { prev = JSON.parse(localStorage.getItem(visitKey) || "null"); } catch (e) { prev = null; }
      var base = rxData.baseline;
      var rankStr = function (r) { return r == null ? "순위권 밖" : "#" + r; };
      if (prev && prev.weekLabel && prev.weekLabel !== base.weekLabel && revisit) {
        var parts = [];
        parts.push("4주 언급 " + (prev.mentions4w == null ? "—" : prev.mentions4w) + "→" + (base.mentions4w == null ? "—" : base.mentions4w));
        parts.push("순위 " + rankStr(prev.rank) + "→" + rankStr(base.rank));
        parts.push("이번 주 언급 AI " + (prev.ourWeekAi == null ? "—" : prev.ourWeekAi) + "→" + (base.ourWeekAi == null ? "—" : base.ourWeekAi) + "곳");
        revisit.hidden = false;
        revisit.textContent = "재진 — 지난 방문(" + prev.weekLabel + ") 대비: " + parts.join(" · ") + ". 처방을 반영했다면 이번 주 새 처방을 확인해 보세요.";
      } else if (prev && prev.weekLabel === base.weekLabel && revisit) {
        revisit.hidden = false;
        revisit.textContent = "이번 주 처방을 다시 열었어요 — 이번 주 복약 체크는 위에 저장돼 있어요.";
      }
      try {
        localStorage.setItem(visitKey, JSON.stringify({
          weekLabel: base.weekLabel, rank: base.rank, score: base.score, mentions4w: base.mentions4w,
          ourWeekAi: base.ourWeekAi, at: new Date().toISOString()
        }));
      } catch (e) { /* noop */ }
      /* 최근 본 처방전 */
      try {
        var rk = "geodoctor:recent:v5";
        var list = JSON.parse(localStorage.getItem(rk) || "[]") || [];
        list = list.filter(function (x) { return !(x.regionId === rxData.regionId && x.categoryKey === rxData.categoryKey && x.brandId === rxData.brandId); });
        list.unshift({
          regionId: rxData.regionId, categoryKey: rxData.categoryKey, brandId: rxData.brandId,
          regionName: rxData.regionName, categoryName: rxData.categoryName, brandName: rxData.brandName,
          headline: currentCandidate().headline, weekLabel: rxData.weekLabel, at: new Date().toISOString()
        });
        localStorage.setItem(rk, JSON.stringify(list.slice(0, 5)));
      } catch (e) { /* noop */ }
    }

    /* ---- 복사 · 인쇄 · 공유 ---- */
    $all("[data-copy-text]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var ta = document.getElementById(btn.getAttribute("data-copy-text"));
        copyText(ta ? ta.value : "").then(function (ok) {
          showToast(ok ? "복사했어요 — 그대로 붙여 넣어 보세요." : "복사에 실패했어요. 길게 눌러 복사해 주세요.");
        });
      });
    });
    var printBtn = document.getElementById("rx-print-btn");
    if (printBtn) printBtn.addEventListener("click", function () { window.print(); });
    var shareBtn = document.getElementById("rx-share-btn");
    if (shareBtn) {
      shareBtn.addEventListener("click", function () {
        var c = currentCandidate();
        var payload = { title: "GEO 닥터 — " + rxData.brandName + " 이번 주 처방전", text: c.headline + " · " + rxData.weekLabel, url: window.location.href.split("?")[0] };
        if (navigator.share) {
          navigator.share(payload).then(function () { showToast("공유 창을 열었어요."); }).catch(function () { /* 취소 */ });
        } else {
          copyText(payload.url).then(function (ok) { showToast(ok ? "처방전 주소를 복사했어요" : "주소를 복사하지 못했어요"); });
        }
      });
    }
  }

  /* ================= 최근 본 처방전 (홈) ================= */
  (function renderRecent() {
    var listEl = document.getElementById("recent-list");
    var card = document.getElementById("recent-card");
    if (!listEl || !card) return;
    var list = [];
    try { list = JSON.parse(localStorage.getItem("geodoctor:recent:v5") || "[]") || []; } catch (e) { list = []; }
    if (!list.length) { card.hidden = true; return; }
    card.hidden = false;
    listEl.innerHTML = list.map(function (x) {
      var href = "/rx/" + encodeURIComponent(x.regionId) + "/" + encodeURIComponent(x.categoryKey) + "/" + encodeURIComponent(x.brandId);
      return '<li><a href="' + href + '"><span><strong>' + esc(x.regionName) + " " + esc(x.categoryName) + " · " + esc(x.brandName) + "</strong><br><small>" + esc(x.headline || "") + '</small></span><small>' + esc(x.weekLabel || "") + "</small></a></li>";
    }).join("");
  })();

  /* ================= 홈: 입력 폼 + 시트 ================= */
  var form = document.getElementById("diagnosis-form");
  if (form) {
    var index = readJSON("geo-index-data") || { regions: [], categories: [], brands: [] };
    var state = { region: null, category: null, brand: null };

    function leavesFor(regionId) {
      var r = index.regions.find(function (x) { return x.id === regionId; });
      return r ? r.leaves : [];
    }
    function findCategory(key) {
      return index.categories.find(function (c) { return c.key === key; });
    }
    function brandsFor(regionId, categoryKey) {
      return index.brands.filter(function (b) { return b.regionId === regionId && b.categoryKey === categoryKey; });
    }
    function isPublished(regionId, categoryKey) {
      var leaf = leavesFor(regionId).find(function (l) { return l.key === categoryKey; });
      return !!(leaf && leaf.published);
    }
    function pickDefaultBrand(regionId, categoryKey) {
      if (!isPublished(regionId, categoryKey)) return "x";
      var bs = brandsFor(regionId, categoryKey);
      var primary = bs.find(function (b) { return b.isPrimary; }) || bs.find(function (b) { return !b.isDemoBrand; }) || bs[0];
      return primary ? primary.id : null;
    }
    function setState(regionId, categoryKey, brandId) {
      state.region = regionId;
      var leaves = leavesFor(regionId);
      if (!categoryKey || !leaves.some(function (l) { return l.key === categoryKey; })) {
        var firstPub = leaves.find(function (l) { return l.published; }) || leaves[0];
        categoryKey = firstPub ? firstPub.key : null;
      }
      state.category = categoryKey;
      if (brandId && brandsFor(regionId, categoryKey).some(function (b) { return b.id === brandId; })) {
        state.brand = brandId;
      } else if (brandId === "x" && !isPublished(regionId, categoryKey)) {
        state.brand = "x";
      } else {
        state.brand = pickDefaultBrand(regionId, categoryKey);
      }
      renderFields();
    }
    function renderFields() {
      var reg = index.regions.find(function (r) { return r.id === state.region; });
      var cat = findCategory(state.category);
      var brand = brandsFor(state.region, state.category).find(function (b) { return b.id === state.brand; });
      var leaf = leavesFor(state.region).find(function (l) { return l.key === state.category; });
      var q = document.querySelector('[data-value="region"]'); if (q) q.textContent = reg ? (reg.fullName || reg.nameKo) : "지역 선택";
      q = document.querySelector('[data-code="region"]'); if (q) q.textContent = state.region || "";
      q = document.querySelector('[data-value="category"]'); if (q) q.textContent = cat ? cat.nameKo : "업종 선택";
      q = document.querySelector('[data-code="category"]'); if (q) q.textContent = state.category || "";
      q = document.querySelector('[data-meta="category"]');
      if (q) q.textContent = cat ? ("질문 " + cat.questions + " · 지역 질문 " + cat.regionalQuestions + " · 브랜드 " + cat.brands + "개") : "";
      q = document.querySelector('[data-value="brand"]');
      if (q) q.textContent = brand ? brand.name : (leaf && !leaf.published ? "공개 전 지역이에요" : "브랜드 선택");
      q = document.querySelector('[data-meta="brand"]');
      if (q) {
        if (brand) {
          if (brand.isDemoBrand) q.textContent = "◇ " + brand.badge + " — 서초구 지역 엔티티(순위권 밖)";
          else q.textContent = "✔ " + (reg ? reg.nameKo : "") + " 지역 엔티티로 찾음";
        } else if (leaf && !leaf.published) {
          q.textContent = "이 지역·업종은 아직 공개 전이에요";
        } else {
          q.textContent = "브랜드를 골라 주세요";
        }
      }
      var brandBtn = document.getElementById("brand-btn");
      if (brandBtn) brandBtn.classList.toggle("field-active", !!brand || (leaf && !leaf.published));
      var cta = document.getElementById("diagnose-cta");
      if (cta) cta.disabled = !(state.region && state.category && state.brand);
      $all("[data-example]").forEach(function (el) {
        var same = el.dataset.region === state.region && el.dataset.category === state.category && el.dataset.brand === state.brand;
        el.classList.toggle("selected", same);
      });
      var err = document.getElementById("form-error");
      if (err) err.hidden = true;
    }

    function openSheet(name) {
      closeSheets();
      var sheet = document.getElementById("sheet-" + name);
      var backdrop = document.getElementById("sheet-backdrop");
      if (!sheet) return;
      sheet.hidden = false;
      if (backdrop) backdrop.hidden = false;
      fillSheet(name, "");
      var search = document.getElementById("sheet-" + name + "-search");
      if (search) { search.value = ""; setTimeout(function () { search.focus(); }, 30); }
    }
    function closeSheets() {
      $all(".sheet").forEach(function (s) { s.hidden = true; });
      var backdrop = document.getElementById("sheet-backdrop");
      if (backdrop) backdrop.hidden = true;
    }
    function fillSheet(name, query) {
      var listEl = document.getElementById("sheet-" + name + "-list");
      if (!listEl) return;
      var q = (query || "").trim().toLowerCase();
      var html = "";
      if (name === "region") {
        var regions = index.regions.filter(function (r) {
          return !q || (r.nameKo + " " + (r.fullName || "") + " " + r.id).toLowerCase().indexOf(q) >= 0;
        });
        html = regions.map(function (r) {
          var leaves = r.leaves || [];
          var anyPub = leaves.some(function (l) { return l.published; });
          var meta = leaves.map(function (l) { return l.categoryName + (l.published ? "" : " · 공개 전"); }).join(" / ");
          return '<button type="button" class="sheet-item' + (r.id === state.region ? " selected" : "") + '" data-pick-region="' + esc(r.id) + '">' +
            "<span><strong>" + esc(r.fullName || r.nameKo) + "</strong><small>" + esc(r.id) + (meta ? " · " + esc(meta) : "") + "</small></span>" +
            '<span class="chip ' + (anyPub ? "chip-mint" : "chip-amber") + '">' + (anyPub ? "공개" : "공개 전") + "</span></button>";
        }).join("");
        if (!html) html = '<p class="sheet-empty">검색 결과가 없어요. 지역 이름을 짧게 입력해 보세요.</p>';
      } else if (name === "category") {
        var leaves2 = leavesFor(state.region).filter(function (l) {
          var c = findCategory(l.key);
          return !q || c && (c.nameKo + " " + c.key).toLowerCase().indexOf(q) >= 0;
        });
        html = leaves2.map(function (l) {
          var c = findCategory(l.key) || { key: l.key, nameKo: l.key, questions: 0, regionalQuestions: 0, brands: 0 };
          return '<button type="button" class="sheet-item' + (c.key === state.category ? " selected" : "") + '" data-pick-category="' + esc(c.key) + '">' +
            "<span><strong>" + esc(c.nameKo) + "</strong><small>" + esc(c.key) + " · 질문 " + c.questions + " · 지역 질문 " + c.regionalQuestions + " · 브랜드 " + c.brands + "개</small></span>" +
            '<span class="chip ' + (l.published ? "chip-mint" : "chip-amber") + '">' + (l.published ? "공개" : "이 지역 미게시") + "</span></button>";
        }).join("");
        if (!html) html = '<p class="sheet-empty">이 지역에서 선택할 수 있는 업종이 없어요. 지역을 먼저 바꿔 보세요.</p>';
      } else if (name === "brand") {
        var bs = brandsFor(state.region, state.category).filter(function (b) {
          return !q || (b.name + " " + b.id).toLowerCase().indexOf(q) >= 0;
        });
        var empty = document.getElementById("sheet-brand-empty");
        var pub = isPublished(state.region, state.category);
        if (empty) {
          empty.hidden = !(bs.length === 0);
          empty.textContent = !pub
            ? "이 지역·업종은 아직 공개 전이에요. 가까운 공개 지역을 홈의 ‘빠른 예시’에서 확인해 보세요."
            : "‘" + (query || "") + "’에 해당하는 브랜드를 찾지 못했어요. 이름을 짧게 입력하거나 지역을 먼저 바꿔 보세요.";
        }
        html = bs.map(function (b) {
          var meta = b.isDemoBrand ? b.badge : (b.rank ? b.rank + "위 · " + (b.score != null ? b.score.toFixed(1) + "점" : "—") : "순위권 밖");
          return '<button type="button" class="sheet-item' + (b.id === state.brand ? " selected" : "") + '" data-pick-brand="' + esc(b.id) + '">' +
            "<span><strong>" + esc(b.name) + "</strong><small>" + esc(meta) + " · " + esc(b.regionId) + " 지역 엔티티</small></span>" +
            '<span class="chip ' + (b.isDemoBrand ? "chip-amber" : "chip-mint") + '">' + esc(b.isDemoBrand ? "예시" : "선택") + "</span></button>";
        }).join("");
      }
      listEl.innerHTML = html;
    }

    document.addEventListener("click", function (ev) {
      var t = ev.target.closest ? ev.target.closest("[data-sheet],[data-close-sheet],[data-pick-region],[data-pick-category],[data-pick-brand],[data-example]") : null;
      if (!t) return;
      if (t.hasAttribute("data-sheet")) { ev.preventDefault(); openSheet(t.getAttribute("data-sheet")); return; }
      if (t.hasAttribute("data-close-sheet")) { closeSheets(); return; }
      if (t.hasAttribute("data-pick-region")) { setState(t.getAttribute("data-pick-region"), null, null); closeSheets(); return; }
      if (t.hasAttribute("data-pick-category")) { setState(state.region, t.getAttribute("data-pick-category"), null); closeSheets(); return; }
      if (t.hasAttribute("data-pick-brand")) { state.brand = t.getAttribute("data-pick-brand"); renderFields(); closeSheets(); showToast("조건을 선택했어요."); return; }
      if (t.hasAttribute("data-example")) {
        setTimeout(function () {
          setState(t.dataset.region, t.dataset.category, t.dataset.brand);
          showToast("조건을 채웠어요. ‘이번 주 처방전 받기’를 눌러 주세요.");
          var card = $(".form-card");
          if (card && card.scrollIntoView) card.scrollIntoView({ behavior: "smooth", block: "start" });
        }, 0);
      }
    });
    var backdrop = document.getElementById("sheet-backdrop");
    if (backdrop) backdrop.addEventListener("click", closeSheets);
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape") closeSheets(); });
    ["region", "category", "brand"].forEach(function (name) {
      var input = document.getElementById("sheet-" + name + "-search");
      if (input) input.addEventListener("input", function () { fillSheet(name, input.value); });
    });

    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      if (!(state.region && state.category && state.brand)) {
        var err = document.getElementById("form-error");
        if (err) { err.textContent = "지역·업종·브랜드 3가지를 모두 골라 주세요."; err.hidden = false; }
        return;
      }
      var target = "/rx/" + encodeURIComponent(state.region) + "/" + encodeURIComponent(state.category) + "/" + encodeURIComponent(state.brand);
      var cta = document.getElementById("diagnose-cta");
      if (cta) { cta.disabled = true; cta.textContent = "AI 6곳 응답 분석 중… (실데이터 최대 15초)"; }
      form.setAttribute("aria-busy", "true");
      var helper = form.querySelector(".helper");
      if (helper) helper.textContent = "GenRank.com API에서 이번 주 응답을 불러와 처방전을 만들고 있어요. 잠시만 기다려 주세요.";
      /* 느린 응답 안내: 8초가 지나면 화면에 안내와 ‘저장본으로 먼저 보기’ 링크를 띄운다 */
      setTimeout(function () {
        var notice = document.getElementById("form-slow");
        if (!notice || notice.hidden === false) return;
        notice.innerHTML = "응답이 평소보다 느려요 — 최대 20초까지 기다리거나, 먼저 <a class=\"gr-link\" href=\"" + esc(target + "?saved=1") + "\">저장본으로 보기 →</a> (지금 화면은 그대로 두면 이어서 처방전으로 넘어가요)";
        notice.hidden = false;
      }, 8000);
      window.location.href = target;
    });

    var params = new URLSearchParams(window.location.search);
    var qRegion = params.get("region") || (index.regions[0] && index.regions[0].id);
    setState(qRegion, params.get("category"), params.get("brand"));
  }

  /* ---------------- 옛 복사 버튼 호환(공유 페이지용) ---------------- */
  var copyLinkBtn = document.getElementById("copy-link-btn");
  if (copyLinkBtn) {
    copyLinkBtn.addEventListener("click", function () {
      copyText(copyLinkBtn.getAttribute("data-share-url") || window.location.href).then(function (ok) {
        showToast(ok ? "링크를 복사했어요" : "복사에 실패했어요. 주소창의 링크를 복사해 주세요.");
      });
    });
  }
  var moreBtn = document.getElementById("more-share-btn");
  if (moreBtn) {
    moreBtn.addEventListener("click", function () {
      var payload = { title: moreBtn.getAttribute("data-share-title"), text: moreBtn.getAttribute("data-share-text"), url: moreBtn.getAttribute("data-share-url") };
      if (navigator.share) {
        navigator.share(payload).then(function () { showToast("공유 창을 열었어요."); }).catch(function () { /* 취소 */ });
      } else {
        copyText(payload.url).then(function (ok) { showToast(ok ? "링크를 복사했어요" : "이미지 저장으로 공유해 보세요."); });
      }
    });
  }
})();
