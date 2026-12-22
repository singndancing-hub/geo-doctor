/* GEO 닥터 — 입력 시트 · localStorage 최근 진단/체크리스트 · 1답변 역전 시뮬레이터 · 공유 */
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
  function round1(x) { return Math.round((x + 1e-9) * 10) / 10; }
  function pct1(c, t) { return t ? round1(c / t * 100) : 0; }

  /* ---------------- localStorage: 최근 본 진단 ---------------- */
  var RECENT_KEY = "geodoctor:recent";
  function loadRecent() {
    try { return JSON.parse(localStorage.getItem(RECENT_KEY) || "[]"); } catch (e) { return []; }
  }
  function saveRecent(item) {
    try {
      var list = loadRecent().filter(function (x) {
        return !(x.region === item.region && x.category === item.category && x.brand === item.brand);
      });
      list.unshift(Object.assign({}, item, { at: new Date().toISOString() }));
      localStorage.setItem(RECENT_KEY, JSON.stringify(list.slice(0, 5)));
    } catch (e) { /* 저장소가 막혀 있어도 화면은 정상 동작 */ }
  }
  function renderRecent() {
    var listEl = document.getElementById("recent-list");
    var card = document.getElementById("recent-card");
    if (!listEl || !card) return;
    var list = loadRecent();
    if (!list.length) { card.hidden = true; return; }
    card.hidden = false;
    listEl.innerHTML = list.map(function (x) {
      var href = "/diagnose/" + encodeURIComponent(x.region) + "/" + encodeURIComponent(x.category) + "/" + encodeURIComponent(x.brand);
      var tail = x.rank ? ("#" + x.rank + " · " + (x.score != null ? Number(x.score).toFixed(1) + "점" : "—")) : "순위권 밖";
      return '<li><a href="' + href + '"><span><strong>' + esc(x.regionName) + " " + esc(x.categoryName) + "</strong><br><small>" + esc(x.brandName) + '</small></span><small>' + esc(tail) + "</small></a></li>";
    }).join("");
  }
  var recentItem = readJSON("geo-recent-data");
  if (recentItem && recentItem.region) saveRecent(recentItem);
  renderRecent();

  /* ---------------- 홈: 입력 폼 + 시트 ---------------- */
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
          showToast("조건을 채웠어요. ‘AI 입소문 진단하기’를 눌러 주세요.");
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
      // 느린 응답 안내: 실데이터 모드에서는 GenRank API 호출로 수 초~십수 초 걸릴 수 있다
      var cta = document.getElementById("diagnose-cta");
      if (cta) { cta.disabled = true; cta.textContent = "AI 6곳 응답 분석 중… (실데이터 최대 15초)"; }
      form.setAttribute("aria-busy", "true");
      var helper = form.querySelector(".helper");
      if (helper) helper.textContent = "GenRank.com API에서 이번 주 응답을 불러오고 있어요. 잠시만 기다려 주세요.";
      window.location.href = "/diagnose/" + encodeURIComponent(state.region) + "/" + encodeURIComponent(state.category) + "/" + encodeURIComponent(state.brand);
    });

    // 초기 상태: URL 쿼리 → 없으면 첫 큐레이션 조합(서초 치과 81도치과)
    var params = new URLSearchParams(window.location.search);
    var qRegion = params.get("region") || (index.regions[0] && index.regions[0].id);
    var qCategory = params.get("category");
    var qBrand = params.get("brand");
    setState(qRegion, qCategory, qBrand);
  }

  /* ---------------- 처방전: 주간 체크리스트 localStorage ---------------- */
  var checklist = $(".check-list");
  if (checklist) {
    var ckey = checklist.getAttribute("data-checklist-key") || "geodoctor:checklist";
    var boxes = $all(".check-box", checklist);
    var status = document.getElementById("check-status");
    function loadChecks() {
      try { return JSON.parse(localStorage.getItem(ckey) || "{}"); } catch (e) { return {}; }
    }
    function saveChecks() { try { localStorage.setItem(ckey, JSON.stringify(obj)); } catch (e) {} }
    function renderStatus() {
      if (!status) return;
      var done = boxes.filter(function (b) { return b.checked; }).length;
      status.textContent = done ? ("저장됨 · " + done + "/" + boxes.length + " 완료 — 이 브라우저에만 저장돼요.") : "";
    }
    var obj = loadChecks();
    boxes.forEach(function (b) {
      var id = b.getAttribute("data-check-id");
      if (obj[id]) b.checked = true;
      b.addEventListener("change", function () {
        obj[id] = b.checked;
        saveChecks();
        renderStatus();
        showToast(b.checked ? "체크 완료 — 이 브라우저에 저장했어요." : "체크를 해제했어요.");
      });
    });
    renderStatus();
  }

  /* ---------------- 1답변 역전 시뮬레이터 (홈·진단·처방전 공용) ---------------- */
  function initSimulator(cfg) {
    var simData = readJSON(cfg.dataId);
    var simInitial = readJSON(cfg.initialId);
    if (!simData || !simInitial) return;
    var root = cfg.root ? $(cfg.root) : document;
    if (!root) return;
    var prefix = cfg.prefix || "";
    function idOf(n) { return prefix ? prefix + n.replace(/^sim-/, "") : n; }
    function byId(n) { return document.getElementById(idOf(n)); }
    function setText(n, val) { var el = byId(n); if (el) el.textContent = val; }
    var simState = { surface: simInitial.surfaceId, extra: simInitial.extraRequested || 1 };
    function surfaceObj(id) {
      return (simData.surfaces || []).find(function (s) { return s.modelId === id; });
    }
    function renderSim() {
      var s = surfaceObj(simState.surface) || (simData.surfaces || [])[0];
      if (!s) return;
      var k = Math.max(1, Math.min(5, parseInt(simState.extra, 10) || 1));
      var trialsM = s.trials4w || 4;
      var oldM = s.mentions4w || 0;
      var newM = Math.min(trialsM, oldM + k);
      var added = newM - oldM;
      var totalOld = simData.our.mentions4w;
      var totalNew = totalOld + added;
      var trialsTotal = simData.trialsTotal || 1;
      var ourScore = simData.our.score;
      var targetScore = simData.target ? simData.target.score : null;
      var maxW = simData.maxWeight || 1;
      var projected = null, gain = null, beats = null, gapAfter = null;
      if (ourScore != null && simData.perMentionTarget != null && added > 0) {
        gain = round1(simData.perMentionTarget * (s.weight / maxW) * added);
        projected = round1(ourScore + gain);
      }
      if (projected != null && targetScore != null) {
        gapAfter = round1(Math.max(0, targetScore - projected));
        beats = projected >= targetScore;
      }
      setText("sim-surface-name", s.shortName || s.name);
      setText("sim-surface-weight", s.weightPct);
      setText("sim-added", added);
      setText("sim-old-mentions", totalOld);
      setText("sim-new-mentions", totalNew);
      setText("sim-old-rate", pct1(totalOld, trialsTotal).toFixed(1));
      setText("sim-new-rate", pct1(totalNew, trialsTotal).toFixed(1));
      setText("sim-old-score", ourScore != null ? Number(ourScore).toFixed(1) : "—");
      setText("sim-new-score", projected != null ? projected.toFixed(1) : "—");
      setText("sim-target-score", targetScore != null ? Number(targetScore).toFixed(1) : "—");
      setText("sim-missing", simData.missingCount - (s.missing ? 1 : 0));
      var beatsEl = byId("sim-beats");
      if (beatsEl) {
        beatsEl.classList.remove("win", "lose");
        if (beats === true) { beatsEl.classList.add("win"); beatsEl.textContent = (simData.target.rank || 10) + "위 역전 예상 ✓"; }
        else if (beats === false) { beatsEl.classList.add("lose"); beatsEl.innerHTML = '격차 <span id="' + esc(idOf("sim-gap-after")) + '">' + esc(gapAfter.toFixed(1)) + "</span>점 남음"; }
        else { beatsEl.textContent = "점수 미공개"; }
      }
      var list = byId("sim-channels-list");
      if (list) {
        var chs = (s.channels || []).slice(0, 3);
        if (!chs.length) {
          list.innerHTML = '<li class="muted">이 AI의 이번 주 인용 출처가 수집되지 않았어요.</li>';
        } else {
          list.innerHTML = chs.map(function (c) {
            var doms = (c.topDomains || []).slice(0, 2).map(function (d) { return d.domain; }).join(", ");
            return '<li><span class="source-dot" style="background:' + esc(c.color) + '"></span><strong>' + esc(c.label) + "</strong>" +
              "<span>" + c.count + "/" + c.total + "건 (" + Number(c.pct).toFixed(1) + "%)" + (c.fallback ? " · 전체 인용 유형 기준" : "") + "</span>" +
              (doms ? "<em>" + esc(doms) + "</em>" : "") + "</li>";
          }).join("");
        }
      }
      $all(".sim-chip", root).forEach(function (b) { b.classList.toggle("selected", b.getAttribute("data-sim-surface") === simState.surface); });
      $all(".extra-btn", root).forEach(function (b) { b.classList.toggle("selected", parseInt(b.getAttribute("data-extra"), 10) === k); });
    }
    $all(".sim-chip", root).forEach(function (b) {
      b.addEventListener("click", function () { simState.surface = b.getAttribute("data-sim-surface"); renderSim(); });
    });
    $all(".extra-btn", root).forEach(function (b) {
      b.addEventListener("click", function () { simState.extra = parseInt(b.getAttribute("data-extra"), 10); renderSim(); });
    });
    renderSim();
  }
  initSimulator({ dataId: "sim-data", initialId: "sim-initial" });
  initSimulator({ dataId: "home-sim-data", initialId: "home-sim-initial", prefix: "hsim-", root: "#home-sim" });

  /* ---------------- 주간 실행 브리프 (홈 — AI 칩/답변 수에 따라 즉시 갱신) ---------------- */
  function initBrief(cfg) {
    var data = readJSON(cfg.dataId), init = readJSON(cfg.initialId);
    if (!data || !init) return;
    var root = cfg.root ? $(cfg.root) : document;
    if (!root) return;
    var prefix = cfg.prefix || "";
    function byId(n) { return document.getElementById(prefix + n); }
    function setText(n, v) { var el = byId(n); if (el) el.textContent = v; }
    function fmt1(x) { return (x == null || isNaN(x)) ? "—" : (Math.round((x + 1e-9) * 10) / 10).toFixed(1); }
    function fmt0(x) {
      if (x == null || isNaN(x)) return "—";
      var r = Math.round(x * 10) / 10;
      return (r % 1 === 0) ? String(r) : r.toFixed(1);
    }
    function briefFor(id) { return (data.briefs || []).filter(function (b) { return b.modelId === id; })[0]; }
    function surfaceFor(id) { return (data.surfaces || []).filter(function (s) { return s.modelId === id; })[0]; }
    var state = { surface: init.surfaceId, extra: init.extraRequested || 1 };
    function renderBrief() {
      var b = briefFor(state.surface);
      var s = surfaceFor(state.surface);
      if (!b || !s) return;
      var k = Math.max(1, Math.min(5, parseInt(state.extra, 10) || 1));
      var trialsM = s.trials4w || 4, oldM = s.mentions4w || 0;
      var added = Math.max(0, Math.min(trialsM, oldM + k) - oldM);
      var ourScore = data.our ? data.our.score : null;
      var ourRank = data.our ? data.our.rank : null;
      var targetScore = data.target ? data.target.score : null;
      var targetRank = data.target ? (data.target.rank || 10) : 10;
      var maxW = data.maxWeight || 1;
      var gain = (data.perMentionTarget != null && added > 0) ? round1(data.perMentionTarget * (s.weight / maxW) * added) : null;
      var projected = (ourScore != null && gain != null) ? round1(ourScore + gain) : null;
      var beats = (projected != null && targetScore != null) ? (projected >= targetScore) : null;
      var gapAfter = (projected != null && targetScore != null) ? round1(Math.max(0, targetScore - projected)) : null;
      var projRank = null;
      if (projected != null && data.rankReliable && data.scores && data.scores.length) {
        var above = 0;
        data.scores.forEach(function (sc) { if (sc > projected + 1e-9) above += 1; });
        projRank = 1 + above;
      }
      var rankLine = (projRank != null && ourRank != null) ? (" (" + ourRank + "위 → " + projRank + "위)") : "";
      var verdict = beats === true ? (targetRank + "위 역전 예상 ✓" + rankLine)
        : (beats === false ? ("격차 " + fmt1(gapAfter) + "점 남음") : "점수 미공개");
      setText("brief-surface", b.shortName);
      setText("brief-added", String(added));
      setText("brief-proj", projected != null ? projected.toFixed(1) : "—");
      var vEl = byId("brief-verdict");
      if (vEl) { vEl.textContent = verdict; vEl.classList.toggle("is-win", beats === true); }
      setText("brief-channel", b.channelLabel);
      setText("brief-domain", b.domainList);
      setText("brief-surf2", b.shortName);
      setText("brief-surf3", b.shortName);
      setText("brief-ctotal", b.channelTotal != null ? String(b.channelTotal) : "—");
      setText("brief-ccount", b.count != null ? String(b.count) : "—");
      setText("brief-share2", b.sharePct != null ? String(b.sharePct) : "—");
      setText("brief-weight", fmt0(b.weightPct));
      setText("brief-deficit", fmt0(b.deficitPct));
      setText("brief-share", b.sharePct != null ? String(b.sharePct) : "—");
      setText("brief-eff", b.efficiencyScore != null ? String(b.efficiencyScore) : "—");
      var ta = document.getElementById("brief-copy-text");
      if (ta) {
        var paras = $all(".snippet p", root).map(function (p) { return p.textContent.trim(); }).join("\n");
        var faqTa = document.getElementById("faq-copy-text");
        var lines = [
          "[GEO 닥터 주간 1답변 역전 작전 브리프] " + (data.brand ? data.brand.name : "") + " · " + (data.weekLabel || ""),
          "이번 주 뒤집을 1곳: " + b.shortName + " × " + b.channelLabel + " (역전 효율 " + (b.efficiencyScore != null ? b.efficiencyScore : "—") + ")",
          "근거: 가중치 " + fmt0(b.weightPct) + "% × 언급 결손 " + fmt0(b.deficitPct) + "% × 채널 점유 " + (b.sharePct != null ? b.sharePct : "—") + "%",
          "가정: " + b.shortName + " " + added + "답변 추가 → 예상 " + (projected != null ? projected.toFixed(1) : "—") + "점 · " + verdict,
          "",
          "[어디에] " + b.channelLabel + " · " + b.domainList,
          "",
          "[추가할 문단 초안]",
          paras,
          "",
          "[FAQ 3문항]",
          faqTa ? faqTa.value : "",
          "",
          "[확인] " + (data.checkLabel || "다음 측정 주 월요일 09:00 KST") + " · 출처: GenRank.com"
        ];
        ta.value = lines.join("\n");
      }
      var qs = "?surface=" + encodeURIComponent(state.surface) + "&extra=" + k;
      ["hsim-battle-link", "hsim-md-link"].forEach(function (id) {
        var a = document.getElementById(id);
        if (a) { var base = (a.getAttribute("href") || "").split("?")[0]; a.setAttribute("href", base + qs); }
      });
    }
    $all(".sim-chip", root).forEach(function (b) { b.addEventListener("click", function () { state.surface = b.getAttribute("data-sim-surface"); renderBrief(); }); });
    $all(".extra-btn", root).forEach(function (b) { b.addEventListener("click", function () { state.extra = parseInt(b.getAttribute("data-extra"), 10); renderBrief(); }); });
    renderBrief();
  }
  initBrief({ dataId: "home-sim-data", initialId: "home-sim-initial", prefix: "hsim-", root: "#home-sim" });

  /* ---------------- 처방전 텍스트 복사 ---------------- */
  $all("[data-copy-target]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var ta = document.getElementById(btn.getAttribute("data-copy-target"));
      copyText(ta ? ta.value : "").then(function (ok) {
        showToast(ok ? "처방전 요약을 복사했어요 — 메신저에 붙여 넣어 보세요." : "복사에 실패했어요. 처방전을 길게 눌러 복사해 주세요.");
      });
    });
  });

  /* ---------------- 공유: 링크 복사 · 더보기 ---------------- */
  var copyBtn = document.getElementById("copy-link-btn");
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
  if (copyBtn) {
    copyBtn.addEventListener("click", function () {
      copyText(copyBtn.getAttribute("data-share-url") || window.location.href).then(function (ok) {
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
        copyText(payload.url).then(function (ok) { showToast(ok ? "링크를 복사했어요 (이 브라우저는 공유 창이 없어요)" : "이미지 저장으로 공유해 보세요."); });
      }
    });
  }
})();
