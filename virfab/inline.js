"use strict";

const inlineView = (() => {
  const limits = ["lsl", "target", "usl", "lcl", "cl", "ucl"];
  const dimensions = [
    "model",
    "tool",
    "chamber",
    "recipe",
    "source_tool",
    "source_chamber",
    "source_recipe",
  ];
  const stepName = (k) => k + " · " + master.steps[k].action_ko;
  const panels = {
    data: "ixData",
    map: "ixMap",
    spc: "ixSpc",
    tools: "ixTools",
  };
  const number = (v) =>
    v == null
      ? "—"
      : Number.isFinite(v)
        ? Number(v.toPrecision(6)).toLocaleString("ko-KR", {
            maximumSignificantDigits: 6,
          })
        : String(v);
  const label = (r) => r.lot + " · " + r.uid + " · " + r.visit + "회";
  const formatted = (r) => r.result ?? number(r.mean);
  let context = null,
    preset = null,
    ticket = 0,
    report = null,
    snapshot = null,
    saves = [],
    mode = "data",
    dirty = false,
    lotSignature;
  const el = (tag, text = "", cls = "") => {
    const n = node(tag, text);
    if (cls) n.className = cls;
    return n;
  };
  const message = (text, bad = false) => {
    $("ixMessage").textContent = text;
    $("ixMessage").classList.toggle("ixBad", bad);
  };
  const endpoint = (suffix = "", body) =>
    api("runs/" + encodeURIComponent(run) + "/inline" + suffix, body);
  function reset() {
    context = report = snapshot = preset = lotSignature = null;
    ticket++;
    saves = [];
    mode = "data";
    dirty = false;
    $("ixBody").hidden = $("ixSaveBox").hidden = true;
    $("ixName").value = "";
    $("ixSaved").replaceChildren();
    $("ixLots").replaceChildren();
    $("ixStamp").textContent = "";
    message("");
  }
  for (const key of limits) {
    const l = el("label", key === "target" ? "Target" : key.toUpperCase()),
      input = el("input");
    input.type = "number";
    input.step = "any";
    input.id = "ix_" + key;
    input.placeholder =
      key.startsWith("c") || key.endsWith("cl") ? "자동" : "미지정";
    l.append(input);
    $("ixLimitsRow").append(l);
  }
  function selectedLots() {
    return [...$("ixLots").querySelectorAll("input:checked")].map(
      (c) => c.value,
    );
  }
  function lotTitle() {
    const selected = selectedLots();
    $("ixLotTitle").textContent = selected.length
      ? selected.slice(0, 3).join(", ") +
        (selected.length > 3 ? " 외 " + (selected.length - 3) + "개" : "")
      : "전체 Lot";
  }
  function lotOptions() {
    const keys = Object.keys(state.lots).sort(),
      key = JSON.stringify(keys);
    if (key === lotSignature) return;
    lotSignature = key;
    const selected = new Set(selectedLots());
    $("ixLots").replaceChildren(
      ...keys.map((k) => {
        const l = el("label"),
          c = el("input");
        c.type = "checkbox";
        c.value = k;
        c.checked = selected.has(k);
        l.append(c, document.createTextNode(k));
        return l;
      }),
    );
    lotTitle();
  }
  function selectLots(keys) {
    const pool = new Set(keys);
    for (const box of $("ixLots").querySelectorAll("input"))
      box.checked = pool.has(box.value);
    lotTitle();
  }
  function facets(opts = {}, f = {}) {
    for (const k of dimensions) {
      const v = f[k] || "";
      const keys = new Set(opts[k] || []);
      if (v) keys.add(v);
      choices("ix_" + k, [["", "전체"], ...[...keys].map((x) => [x])]);
      $("ix_" + k).value = v;
    }
  }
  function setSource(step, value) {
    const steps = Object.keys(master.steps)
      .filter((k) => k < step)
      .sort()
      .map((k) => [k, stepName(k)]);
    for (const id of ["ixSource", "ixSourceQuick"]) {
      choices(id, steps);
      $(id).value = value;
    }
  }
  function changeMetric() {
    const categorical = $("ixMetric").value === "RESIDUE";
    $("ixLimits").hidden = categorical;
    $("ixLimits").open = false;
    for (const key of limits) $("ix_" + key).value = "";
  }
  function changeStep() {
    const step = $("ixStep").value,
      spec = master.inline[step];
    choices(
      "ixMetric",
      Object.entries(spec.metrics)
        .sort(([a], [b]) => Number(a === "RESIDUE") - Number(b === "RESIDUE"))
        .map(([k, u]) => [k, k + " · " + u]),
    );
    setSource(step, spec.source);
    changeMetric();
    facets();
  }
  // The expanded millisecond inputs remain the source for absolute windows.
  const dayMs = 86400000;
  const timeFields = ["ixStart", "ixEnd"];
  function showWindow(mode) {
    $("ixPeriod").value = mode;
    $("ixWindow").hidden = mode !== "custom";
    for (const id of timeFields) {
      const ms = $(id).valueAsNumber;
      const day = $(id + "Day"),
        time = $(id + "Time");
      day.disabled = time.disabled = mode !== "custom";
      day.value = Number.isFinite(ms) ? Math.floor(ms / dayMs) : "";
      time.valueAsNumber = Number.isFinite(ms) ? ms % dayMs : NaN;
    }
  }
  $("ixPeriod").onchange = () => {
    const mode = $("ixPeriod").value;
    $("ixStart").value = mode === "custom" ? 0 : "";
    $("ixEnd").value = mode === "custom" ? $("ixAsOf").value || state.ms : "";
    showWindow(mode);
  };
  for (const id of timeFields) {
    $(id).oninput = () => showWindow("custom");
    const day = $(id + "Day"),
      time = $(id + "Time");
    day.oninput = time.oninput = () => {
      $(id).value =
        day.value || time.value
          ? Number(day.value) * dayMs + (time.valueAsNumber || 0)
          : "";
    };
  }
  function setup(filter = {}) {
    const steps = Object.keys(master.inline);
    const pubs = state.publications.filter(
      (p) =>
        steps.includes(p.step) &&
        (!filter.lots?.length || filter.lots.includes(p.lot)) &&
        (!filter.uid || p.uid === filter.uid),
    );
    const selected =
      filter.step ||
      (pubs.some((p) => p.step === "M07.09")
        ? "M07.09"
        : pubs.at(-1)?.step || "M07.09");
    choices(
      "ixStep",
      steps.map((k) => [k, stepName(k)]),
    );
    $("ixStep").value = selected;
    changeStep();
    if (filter.metric) $("ixMetric").value = filter.metric;
    changeMetric();
    if (filter.source) setSource(selected, filter.source);
    for (const key of limits) $("ix_" + key).value = filter[key] ?? "";
    for (const [id, k] of [
      ["ixUid", "uid"],
      ["ixStart", "start"],
      ["ixEnd", "end"],
      ["ixAsOf", "as_of"],
      ["ixExperiment", "experiment"],
    ])
      $(id).value = filter[k] ?? "";
    showWindow("start" in filter || "end" in filter ? "custom" : "all");
    $("ixSearch").value = "";
    $("ixSearch").oninput();
    selectLots(filter.lots || []);
    for (const id of ["ixLotsBox", "ixMore", "ixLimits"]) $(id).open = false;
    facets({}, filter);
  }
  function render() {
    lotOptions();
    const ids = values(state.experiments).map((e) => [
      e.id,
      e.id + " · " + e.title,
    ]);
    choices("ixExperiment", [["", "전체"], ...ids]);
    if (context !== run || preset) {
      context = run;
      setup(preset || {});
      preset = null;
      return load();
    }
  }
  function filters() {
    const f = {
      step: $("ixStep").value,
      metric: $("ixMetric").value,
      source: $("ixSource").value,
      lots: selectedLots(),
    };
    for (const [k, id] of [
      ["experiment", "ixExperiment"],
      ["uid", "ixUid"],
    ])
      if ($(id).value.trim()) f[k] = $(id).value.trim();
    for (const [k, id] of [
      ["as_of", "ixAsOf"],
      ["start", "ixStart"],
      ["end", "ixEnd"],
      ...limits.map((k) => [k, "ix_" + k]),
    ]) {
      if ($(id).value !== "") f[k] = Number($(id).value);
    }
    for (const k of dimensions)
      if ($("ix_" + k).value) f[k] = $("ix_" + k).value;
    const mode = $("ixPeriod").value;
    if (mode !== "all" && mode !== "custom") f.last_hours = Number(mode);
    return f;
  }
  function controls(disabled) {
    for (const id of ["ixCSV", "ixXLSX"]) $(id).disabled = disabled;
    $("ixSave").disabled =
      disabled ||
      !!snapshot ||
      !can("SAVE_ANALYSIS") ||
      state.status === "CLOSED";
  }
  function mark() {
    ticket++;
    dirty = true;
    controls(true);
    $("ixBody").hidden = true;
    message("조건이 변경됐습니다. 조회를 눌러 적용하세요.");
  }
  async function load(saved = null) {
    const request = ++ticket;
    controls(true);
    $("ixBody").hidden = true;
    message("공개 계측값과 실행 기록을 대조하고 있습니다…");
    try {
      const r = await endpoint("", saved ? { snapshot: saved } : filters());
      if (request !== ticket) return;
      report = r;
      snapshot = saved;
      dirty = false;
      if (saved) setup({ ...r.filters, as_of: r.as_of_ms });
      facets(r.options, r.filters);
      $("ixStamp").textContent = [
        r.run,
        stepName(r.filters.step),
        r.filters.metric + " (" + r.unit + ")",
        "측정 " +
          fabStamp(r.filters.start ?? 0) +
          " ~ " +
          fabStamp(r.filters.end ?? r.as_of_ms),
        "공개 " + fabStamp(r.as_of_ms) + " 기준",
        saved ? saved.id + " v" + saved.rev : "",
      ]
        .filter(Boolean)
        .join(" · ");
      if (!r.rows.length) {
        message(
          "이 조건에 공개된 계측값이 없습니다. 공정 진행 상황과 Lot·실험·공개 시점을 확인하세요.",
        );
        return;
      }
      controls(false);
      const notes = [];
      if (r.excluded)
        notes.push(
          "실패·검출한계 미만 " + r.excluded + "건을 평균에서 제외했습니다.",
        );
      if (r.groups.model.length > 1)
        notes.push(
          "서로 다른 계측 모델이 포함됩니다. 모델 필터로 분리해 비교하세요.",
        );
      message(notes.join(" "));
      $("ixBody").hidden = false;
      const opts = r.rows.map((v, i) => [String(i), label(v)]);
      for (const id of ["ixRawChoice", "ixA", "ixB"]) choices(id, opts);
      $("ixRawChoice").value = $("ixA").value = "0";
      $("ixB").value = String(Math.min(1, r.rows.length - 1));
      choices("ixMapLot", [["", "전체 Lot"], ...r.lots.map((k) => [k])]);
      $("ixMapLot").value = "";
      const s = r.summary;
      const cards = [
        ["Lot", r.lots.length],
        ["Wafer / 방문", r.uids + " / " + r.rows.length],
        ["측정 기록", r.attempts + "건"],
      ];
      if (r.chart)
        cards.push(
          ["평균 · " + r.unit, number(s.mean)],
          ["방문 간 표준편차", number(s.sd)],
          ["SPC 이상", r.chart.alerts + "건"],
        );
      else
        for (const name of ["CLEAR", "REVIEW", "UNKNOWN"])
          cards.push([name, r.rows.filter((x) => x.result === name).length]);
      facts("ixFacts", cards);
      for (const b of $("ixTabs").children)
        b.hidden = !r.chart && ["map", "spc"].includes(b.dataset.ix);
      switchTab(!r.chart && ["map", "spc"].includes(mode) ? "data" : mode);
    } catch (e) {
      if (request !== ticket) return;
      message(
        {
          INVALID_WINDOW: "측정 시작과 종료 시각을 확인하세요.",
          INVALID_LIMIT:
            "LSL < Target < USL, LCL < CL < UCL 순서와 양쪽 관리한계를 확인하세요.",
          FUTURE_DATA: "현재까지 공개된 가상 시각을 입력하세요.",
        }[e.code || e.message] || e.message,
        true,
      );
    }
  }
  $("ixFilters").onsubmit = (e) => {
    e.preventDefault();
    load();
  };
  $("ixFilters").oninput = (e) => {
    if (e.target.id !== "ixSearch") mark();
  };
  $("ixStep").onchange = () => {
    changeStep();
    load();
  };
  $("ixMetric").onchange = () => {
    changeMetric();
    load();
  };
  $("ixSource").onchange = $("ixSourceQuick").onchange = (e) => {
    for (const id of ["ixSource", "ixSourceQuick"])
      $(id).value = e.target.value;
    for (const k of dimensions.filter((k) => k.startsWith("source_")))
      $("ix_" + k).value = "";
    load();
  };
  $("ixSearch").oninput = () => {
    const q = $("ixSearch").value.trim().toLowerCase();
    for (const l of $("ixLots").children)
      l.hidden = !l.textContent.toLowerCase().includes(q);
  };
  $("ixLots").onchange = lotTitle;
  $("ixAll").onclick = () => {
    selectLots([]);
    mark();
  };
  $("ixReset").onclick = () => {
    setup();
    load();
  };
  $("boardInline").onclick = () => {
    preset = { lots: [boardId] };
    mode = "data";
    page(7);
  };
  $("dataInline").onclick = () => {
    const lot = $("filterLot").value.trim(),
      step = state.publications.find((p) => p.id === $("sample").value)?.step;
    preset = {
      lots: lot ? [lot] : [],
      uid: $("filterUid").value.trim(),
      experiment: $("resultExp").value,
      as_of: $("asof").value,
      step: master.inline[step] ? step : null,
    };
    mode = "data";
    page(7);
  };
  async function listSaved() {
    const scope = run;
    const res = await query("analyses?metric_rev=INLINE%401");
    if (scope !== run) return;
    saves = res.items;
    choices(
      "ixSaved",
      saves.map((r, i) => [
        String(i),
        r.id + " v" + r.rev + " · " + r.actor + " · " + fabStamp(r.ms),
      ]),
    );
    $("ixLoad").disabled = !saves.length;
  }
  $("ixSaveOpen").onclick = () => {
    const box = $("ixSaveBox");
    box.hidden = !box.hidden;
    if (!box.hidden) listSaved();
  };
  $("ixLoad").onclick = () => {
    const s = saves[+$("ixSaved").value];
    if (s) {
      $("ixName").value = s.id;
      load({ id: s.id, rev: s.rev });
    }
  };
  $("ixSave").onclick = async () => {
    const id = $("ixName").value.trim();
    if (!id) return message("분석 ID를 입력하세요.", true);
    const rev = saves.find((s) => s.id === id)?.rev || 0;
    const scope = run;
    await send(
      "SAVE_ANALYSIS",
      { id, rev },
      {
        filters: report.filters,
        metric_rev: report.metric_rev,
        as_of: report.as_of_ms,
      },
    );
    if (scope !== run) return;
    await listSaved();
    $("ixSaved").value = "0";
    message(id + " v" + (rev + 1) + " 저장 완료");
  };
  function download(blob, name) {
    const link = el("a");
    link.href = URL.createObjectURL(blob);
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 2000);
  }
  for (const [id, fmt] of [
    ["ixCSV", "csv"],
    ["ixXLSX", "xlsx"],
  ])
    $(id).onclick = async () => {
      const r = report;
      if (!r || dirty) return;
      const blob = await endpoint(
        "." + fmt,
        snapshot ? { snapshot } : { ...r.filters, as_of: r.as_of_ms },
      );
      download(
        blob,
        r.run + "-" + r.filters.step + "-" + r.filters.metric + "." + fmt,
      );
    };
  const menu = [...$("ixTabs").children];
  menu.forEach((b) => (b.onclick = () => switchTab(b.dataset.ix)));
  function switchTab(next) {
    mode = next;
    for (const [k, id] of Object.entries(panels)) $(id).hidden = k !== mode;
    for (const b of menu)
      b.setAttribute("aria-pressed", String(b.dataset.ix === mode));
    ({ data: dataPane, map: maps, spc: spcPane, tools: toolPane })[mode]();
  }
  function grid(id, rows, action) {
    table(
      id,
      rows,
      rows.length ? Object.keys(rows[0]) : [],
      report.as_of_ms + report.filters.metric,
    );
    if (action)
      $(id)
        .querySelectorAll("tbody tr")
        .forEach((tr, i) =>
          tr.cells[0].replaceChildren(
            draftButton(tr.cells[0].textContent, () => action(i)),
          ),
        );
  }
  function detail(i) {
    $("ixRawChoice").value = String(i);
    if (mode !== "data") switchTab("data");
    else raw();
    reveal("ixRawPanel");
  }
  function raw() {
    const r = report.rows[+$("ixRawChoice").value];
    grid(
      "ixRaw",
      r.raw.map((v) => ({
        위치: v.site,
        "X (mm)": v.x_mm,
        "Y (mm)": v.y_mm,
        반복: v.repeat_id,
        시도: v.attempt,
        항목: v.metric,
        값: number(v.value),
        단위: v.unit,
        품질: v.quality,
        개정: v.rev || 1,
        측정: fabStamp(v.measured_ms),
        공개: fabStamp(v.published_ms),
        관측: v.obs_id,
      })),
    );
  }
  $("ixRawChoice").onchange = raw;
  $("ixWafer").onclick = () => {
    const r = report.rows[+$("ixRawChoice").value];
    openWafer(state.lots[r.lot], r.uid);
  };
  function descriptors(g) {
    return {
      "유효 방문": g.n,
      평균: number(g.mean),
      표준편차: number(g.sd),
      최소: number(g.min),
      중앙값: number(g.median),
      최대: number(g.max),
      Range: number(g.span),
    };
  }
  function groups(id, key) {
    const data = report.groups[key];
    grid(
      id,
      data.map((g) => ({
        그룹: g.group,
        방문: g.visits,
        ...(report.chart ? descriptors(g) : { 판정: g.results }),
      })),
    );
  }
  function dataPane() {
    const r = report;
    $("ixCharts").hidden = !r.chart;
    if (r.chart) {
      series(
        "ixTrend",
        r.rows.map((w) => w.mean),
        [],
      );
      histogram();
    }
    groups("ixByLot", "lot");
    boxes("ixBoxes", "lot");
    $("ixMethod").textContent = r.chart
      ? "UID를 누르면 측정 위치별 값이 열립니다. 반복 평균을 위치별로 동일 가중합니다. 비균일도는 Range ÷ (2 × |평균|) × 100입니다. 가장자리는 반경 120 mm 이상입니다."
      : "잔류 판정은 범주형입니다. UID를 눌러 원시 판정을 확인하세요.";
    grid(
      "ixVisits",
      r.rows.map((w) => ({
        UID: w.uid,
        Lot: w.lot,
        방문: w.visit,
        ...(r.chart
          ? {
              "유효 위치": w.n,
              평균: number(w.mean),
              표준편차: number(w.sd),
              최소: number(w.min),
              최대: number(w.max),
              Range: number(w.span),
              "비균일도 (%)": number(w.nu),
              중심: number(w.center),
              가장자리: number(w.edge),
              "Edge − Center": number(w.delta),
              제외: w.excluded,
            }
          : { 판정: w.result }),
        계측장비: w.tool,
        Recipe: w.recipe,
        측정: fabStamp(w.measured_ms),
      })),
      detail,
    );
    raw();
  }
  $("ixRowsCSV").onclick = () => {
    const lines = [...$("ixVisits").querySelectorAll("tr")].map((tr) =>
      [...tr.cells]
        .map(
          (td) =>
            '"' +
            td.textContent.replace(/^[=+@-]/, "'$&").replaceAll('"', '""') +
            '"',
        )
        .join(","),
    );
    download(
      new Blob(["\uFEFF", lines.join("\r\n")], {
        type: "text/csv;charset=utf-8",
      }),
      run + "-" + report.filters.metric + "-wafers.csv",
    );
  };

  const ns = "http://www.w3.org/2000/svg";
  function svg(parent, tag, attrs = {}, text) {
    const n = document.createElementNS(ns, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text != null) n.textContent = text;
    parent.append(n);
    return n;
  }
  function surface(id, width, height) {
    const box = $(id);
    box.replaceChildren();
    const g = svg(box, "svg", {
      viewBox: "0 0 " + width + " " + height,
      role: "img",
      "aria-label":
        box.parentElement.querySelector("h2")?.textContent || "계측 분포",
    });
    return g;
  }
  const line = (g, x1, y1, x2, y2, stroke, more = {}) =>
    svg(g, "line", { x1, y1, x2, y2, stroke, ...more });
  const txt = (g, x, y, t, anchor = "middle", color = "#50697a", size = 12) =>
    svg(
      g,
      "text",
      { x, y, "text-anchor": anchor, fill: color, "font-size": size },
      t,
    );
  const short = (v) => Number(v.toPrecision(5)).toString();
  const teal = "#087b71",
    navy = "#1f577d",
    red = "#b64023",
    amber = "#b27004",
    light = "#dce6ea";
  function bounds(arr) {
    const valid = arr.filter(Number.isFinite);
    if (!valid.length) return null;
    const lo = Math.min(...valid),
      hi = Math.max(...valid);
    const margin = (hi - lo) * 0.1 || Math.abs(hi) * 0.01 || 1;
    return [lo - margin, hi + margin];
  }
  function chartBase(id, width, range) {
    const g = surface(id, width, 240);
    const left = 72,
      right = width - 25,
      top = 20,
      bottom = 204;
    const [lo, hi] = range;
    const y = (v) => bottom - ((bottom - top) * (v - lo)) / (hi - lo);
    for (let i = 0; i <= 4; i++) {
      const v = lo + ((hi - lo) * i) / 4;
      line(g, left, y(v), right, y(v), light);
      txt(g, left - 7, y(v) + 4, short(v), "end");
    }
    return { g, left, right, top, bottom, y };
  }
  function interact(n, title, action) {
    svg(n, "title", {}, title);
    n.setAttribute("tabindex", "0");
    n.setAttribute("role", "button");
    n.setAttribute("aria-label", title);
    n.addEventListener("click", action);
    n.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        action();
      }
    });
  }
  function series(id, ys, refs, scatter = null) {
    const box = $(id);
    const lines = refs.filter((a) => a[1] != null);
    const range = bounds([...ys, ...lines.map((a) => a[1])]);
    if (!range || !ys.some(Number.isFinite)) {
      box.textContent = "표시할 유효 데이터가 없습니다.";
      return;
    }
    const width = id === "ixTrend" ? 620 : 920;
    const { g, left, right, bottom, y } = chartBase(id, width, range);
    const xvals = scatter ? scatter.map((v) => v.x) : ys.map((_, i) => i + 1);
    const low = Math.min(...xvals),
      high = Math.max(...xvals);
    const x = (v) =>
      left + (right - left) * (high === low ? 0.5 : (v - low) / (high - low));
    const ticks = Math.min(6, high - low + 1);
    for (let i = 0; i < ticks; i++) {
      const v = low + Math.round(((high - low) * i) / Math.max(1, ticks - 1));
      txt(g, x(v), bottom + 20, v);
    }
    for (const [name, value, color] of lines)
      line(g, left, y(value), right, y(value), color, {
        "stroke-dasharray": "6 4",
        "stroke-width": 1.5,
      });
    if (!scatter) {
      let path = "";
      ys.forEach((v, i) => {
        if (v != null)
          path +=
            (i && ys[i - 1] != null ? "L" : "M") + x(i + 1) + " " + y(v) + " ";
      });
      svg(g, "path", {
        d: path,
        fill: "none",
        stroke: teal,
        "stroke-width": 1.9,
      });
    }
    const legend = el("div", "", "ixLegend");
    box.append(legend);
    const hint = el(
      "small",
      scatter
        ? "X · 누적 처리 장수    Y · 방문 평균"
        : "X · 측정 순번    Y · " + report.unit + "   점을 눌러 원시값 보기",
    );
    box.append(hint);
    for (const [name, v, color] of lines) {
      const tag = el("span", name + " " + number(v));
      tag.className =
        color === red ? "ixRed" : color === amber ? "ixAmber" : "ixBlue";
      legend.append(tag);
    }
    ys.forEach((v, i) => {
      if (v == null) return;
      const j = scatter ? scatter[i].index : i,
        r = report.rows[j];
      const title =
        j +
        1 +
        " · " +
        label(r) +
        " · " +
        number(v) +
        " " +
        report.unit +
        " · " +
        fabStamp(r.measured_ms) +
        (scatter ? " · " + scatter[i].group : "");
      const c = svg(g, "circle", {
        cx: x(xvals[i]),
        cy: y(v),
        r: ys.length > 150 ? 3 : 4.5,
        fill: scatter ? scatter[i].color : r.alerts.length ? red : teal,
        stroke: "#fff",
        "stroke-width": 1,
      });
      interact(c, title, () => detail(j));
      c.addEventListener("mouseenter", () => (hint.textContent = title));
      c.addEventListener("focus", () => (hint.textContent = title));
    });
  }
  function histogram() {
    const xs = report.rows.map((w) => w.mean).filter(Number.isFinite),
      s = report.summary;
    if (!xs.length) {
      $("ixHist").textContent = "유효값 없음";
      return;
    }
    const n = s.span ? Math.min(20, Math.ceil(Math.sqrt(xs.length))) : 1;
    const bins = Array(n).fill(0);
    for (const v of xs)
      bins[
        s.span ? Math.min(n - 1, Math.floor(((v - s.min) * n) / s.span)) : 0
      ]++;
    const g = surface("ixHist", 340, 215),
      dx = 300 / n;
    line(g, 20, 177, 320, 177, light);
    bins.forEach((count, i) => {
      const h = (143 * count) / Math.max(...bins);
      const b = svg(g, "rect", {
        x: 21 + i * dx,
        y: 177 - h,
        width: dx - 2,
        height: h,
        rx: 3,
        fill: "#3586a6",
      });
      svg(
        b,
        "title",
        {},
        number(s.min + (s.span * i) / n) +
          " ~ " +
          number(s.min + (s.span * (i + 1)) / n) +
          " · " +
          count +
          "회",
      );
      if (count) txt(g, 20 + (i + 0.5) * dx, 171 - h, count);
    });
    txt(g, 20, 197, short(s.min), "start");
    txt(g, 320, 197, short(s.max), "end");
    $("ixHist").append(el("small", "X · " + report.unit + "    Y · 방문 수"));
  }
  function boxes(id, key) {
    const rows = report.groups[key].filter((g) => g.n);
    $(id).replaceChildren();
    if (!report.chart || !rows.length) return;
    const [lo, hi] = bounds(rows.flatMap((r) => [r.min, r.max]));
    const x = (v) => 200 + (540 * (v - lo)) / (hi - lo);
    const g = surface(id, 840, rows.length * 34 + 48);
    rows.forEach((r, i) => {
      const y = 20 + 34 * i;
      const text = txt(
        g,
        185,
        y + 5,
        r.group.length > 22 ? r.group.slice(0, 20) + "…" : r.group,
        "end",
        navy,
        13,
      );
      svg(text, "title", {}, r.group);
      line(g, x(r.min), y, x(r.max), y, navy, { "stroke-width": 2 });
      for (const v of [r.min, r.max]) line(g, x(v), y - 5, x(v), y + 5, navy);
      svg(g, "rect", {
        x: x(r.q1),
        y: y - 9,
        width: Math.max(1, x(r.q3) - x(r.q1)),
        height: 18,
        rx: 2,
        fill: "#abe6db",
        stroke: teal,
      });
      line(g, x(r.median), y - 10, x(r.median), y + 10, navy, {
        "stroke-width": 2,
      });
      txt(g, 760, y + 4, "n = " + r.n, "start");
    });
    for (let i = 0; i <= 5; i++)
      txt(
        g,
        200 + (540 * i) / 5,
        rows.length * 34 + 28,
        short(lo + ((hi - lo) * i) / 5),
      );
    $(id).append(
      el(
        "small",
        "최소 · 1사분위 · 중앙값 · 3사분위 · 최대   (" + report.unit + ")",
      ),
    );
  }
  function shade(v, range) {
    if (v == null || !range) return "#c6cfd5";
    const t = Math.max(
      0,
      Math.min(1, (v - range[0]) / (range[1] - range[0] || 1)),
    );
    const a = t < 0.5 ? [28, 95, 164] : [243, 244, 216],
      b = t < 0.5 ? [243, 244, 216] : [198, 65, 33];
    return (
      "rgb(" +
      a
        .map((x, i) =>
          Math.round(x + (b[i] - x) * (t < 0.5 ? t * 2 : t * 2 - 1)),
        )
        .join(",") +
      ")"
    );
  }
  function waferCard(title, points, scale, footer, index = null) {
    const card = el("div", "", "ixWafer");
    card.append(el("b", title));
    const g = svg(card, "svg", {
      viewBox: "0 0 320 320",
      role: "img",
      "aria-label": title,
    });
    svg(g, "circle", {
      cx: 160,
      cy: 160,
      r: 149,
      stroke: "#7694a6",
      fill: "#eef5f8",
      "stroke-width": 2,
    });
    for (const r of [60, 120])
      svg(g, "circle", {
        cx: 160,
        cy: 160,
        r,
        fill: "none",
        stroke: "#c6d8e1",
        "stroke-dasharray": "3 4",
      });
    line(g, 13, 160, 307, 160, "#d0dfe5");
    line(g, 160, 13, 160, 307, "#d0dfe5");
    svg(g, "path", {
      d: "M150 309 L160 299 L170 309",
      stroke: "#7997a6",
      fill: "#fff",
    });
    for (const p of points) {
      const a = 160 + p.x,
        b = 160 - p.y;
      const titleText =
        title +
        " · (" +
        p.x +
        ", " +
        p.y +
        ") mm · " +
        number(p.v) +
        " " +
        report.unit;
      const c = svg(g, "circle", {
        cx: a,
        cy: b,
        r: index == null ? (points.length > 13 ? 12 : 16) : 18,
        stroke: "#536b7a",
        fill: shade(p.v, scale),
      });
      interact(c, titleText, () => {
        $("ixSite").textContent = titleText;
      });
      if (index == null && points.length <= 13) {
        const t = txt(
          g,
          a,
          b + 4,
          p.v == null ? "—" : Number(p.v.toPrecision(4)),
          "middle",
          p.v != null &&
            scale &&
            Math.abs((p.v - scale[0]) / (scale[1] - scale[0]) - 0.5) > 0.29
            ? "white"
            : "#14364a",
          10,
        );
        if (t.textContent.length > 4) {
          t.setAttribute("textLength", "26");
          t.setAttribute("lengthAdjust", "spacingAndGlyphs");
        }
        t.setAttribute("pointer-events", "none");
      }
    }
    card.append(el("small", footer));
    if (index != null) {
      card.append(
        draftButton("A로 선택", () => {
          $("ixA").value = index;
          pair();
          reveal("ixMap");
        }),
        draftButton("B로 선택", () => {
          $("ixB").value = index;
          pair();
          reveal("ixMap");
        }),
      );
    }
    return card;
  }
  function scaleFor(rows) {
    const vals = rows
      .flatMap((w) => w.points.map((p) => p.v))
      .filter(Number.isFinite);
    if (!vals.length) return null;
    const min = Math.min(...vals),
      max = Math.max(...vals);
    return min === max ? bounds(vals) : [min, max];
  }
  function scaleText(scale) {
    return scale
      ? "파랑 " +
          number(scale[0]) +
          "    →    빨강 " +
          number(scale[1]) +
          " " +
          report.unit
      : "유효한 측정 위치가 없습니다.";
  }
  function pair() {
    const a = report.rows[+$("ixA").value],
      b = report.rows[+$("ixB").value];
    const scale = scaleFor([a, b]);
    const diff = [];
    for (const p of a.points) {
      const other = b.points.find((v) => v.x === p.x && v.y === p.y);
      if (other && p.v != null && other.v != null)
        diff.push({ ...p, v: other.v - p.v });
    }
    const max = Math.max(...diff.map((p) => Math.abs(p.v)), 0);
    const delta = diff.length
      ? diff.reduce((sum, p) => sum + p.v, 0) / diff.length
      : null;
    const range = max ? [-max, max] : [-1, 1];
    $("ixPair").replaceChildren(
      waferCard(
        "A · " + a.uid,
        a.points,
        scale,
        "평균 " + number(a.mean) + " · 비균일도 " + number(a.nu) + "%",
      ),
      waferCard(
        "B · " + b.uid,
        b.points,
        scale,
        "평균 " + number(b.mean) + " · 비균일도 " + number(b.nu) + "%",
      ),
      waferCard(
        "B − A",
        diff,
        range,
        "공통 " +
          diff.length +
          "점 · 평균 차이 " +
          number(delta) +
          " " +
          report.unit,
      ),
    );
    $("ixSite").textContent =
      (a === b ? "A와 B에 같은 방문이 선택됐습니다. " : "") +
      scaleText(scale) +
      (diff.length
        ? " · 차이 범위 ±" + number(max) + " " + report.unit
        : " · 공통 측정점 없음");
  }
  function gallery() {
    const key = $("ixMapLot").value;
    const selected = report.rows.filter((w) => !key || w.lot === key);
    const scale = scaleFor(selected);
    $("ixScale").textContent = scaleText(scale);
    $("ixGallery").replaceChildren(
      ...selected.map((w) =>
        waferCard(
          label(w),
          w.points,
          scale,
          "평균 " + number(w.mean) + " · " + w.n + "점",
          w.order - 1,
        ),
      ),
    );
  }
  function maps() {
    pair();
    gallery();
  }
  $("ixA").onchange = $("ixB").onchange = pair;
  $("ixMapLot").onchange = gallery;

  function spcPane() {
    const r = report,
      f = r.filters,
      c = r.chart,
      cap = c.capability;
    $("ixLimitText").textContent =
      (f.cl != null
        ? "직접 설정한 관리한계"
        : c.lcl == null
          ? "연속 측정과 변동이 부족해 자동 관리한계를 계산할 수 없습니다."
          : "자동 관리한계 · 이동범위 평균으로 추정") +
      " · " +
      r.unit +
      " · 이상 " +
      c.alerts +
      "건";
    series(
      "ixI",
      r.rows.map((w) => (w.excluded ? null : w.mean)),
      [
        ["LCL", c.lcl, amber],
        ["CL", c.center, navy],
        ["UCL", c.ucl, amber],
        ["LSL", f.lsl, red],
        ["Target", f.target, navy],
        ["USL", f.usl, red],
      ],
    );
    series(
      "ixMR",
      r.rows.map((w) => w.mr),
      [
        ["MR 평균", c.mr_mean, navy],
        ["상한", c.mr_ucl, amber],
      ],
    );
    $("ixWarnings").textContent = [
      cap.n < 20 ? "소표본 · 20회 미만" : "",
      cap.excluded ? "불완전 방문 포함 · 지수 계산 보류" : "",
      !cap.sd ? "산포 추정 불가" : "",
      f.lsl == null && f.usl == null
        ? "규격을 입력하면 지수를 계산합니다."
        : "",
      "지수는 Wafer 방문 평균의 표본 표준편차를 사용한 탐색값입니다. 반복 방문의 독립성과 공정 안정성은 별도로 확인하세요.",
    ]
      .filter(Boolean)
      .join(" · ");
    grid("ixCap", [
      {
        유효: cap.n,
        제외: cap.excluded,
        평균: number(cap.mean),
        표준편차: number(cap.sd),
        LSL: number(cap.lsl),
        USL: number(cap.usl),
        Cp: number(cap.cp),
        Cpk: number(cap.cpk),
        Cpl: number(cap.cpl),
        Cpu: number(cap.cpu),
      },
    ]);
    const rows = r.rows.filter((w) => w.alerts.length);
    grid(
      "ixAlarms",
      rows.map((w) => ({
        UID: w.uid,
        Lot: w.lot,
        방문: w.visit,
        항목: f.metric,
        평균: number(w.mean),
        MR: number(w.mr),
        이상: w.alerts.join(" · "),
        측정: fabStamp(w.measured_ms),
        공개: fabStamp(w.published_ms),
      })),
      (i) => detail(rows[i].order - 1),
    );
    if (!rows.length)
      $("ixAlarms").textContent = "선택한 범위에서 감지된 이상이 없습니다.";
  }
  $("ixSetLimits").onclick = () => {
    $("ixLimits").open = true;
    reveal("ixFilters");
  };
  function toolPane() {
    const dim = $("ixDimension").value;
    const source = dim.startsWith("source_");
    const key = source ? "source_" : "";
    const tools = [
      ...new Set(report.rows.map((w) => w[key + "tool"]).filter(Boolean)),
    ].sort();
    choices(
      "ixDriftTool",
      tools.map((t) => [t]),
    );
    const missing = report.rows.filter((w) => !w.source_tool).length;
    $("ixSourceInfo").textContent =
      stepName(report.filters.source) +
      " → " +
      stepName(report.filters.step) +
      " · 선행 공정 미연결 " +
      missing +
      "건 · 계측 작업 전 해당 UID가 마지막으로 완료한 방문을 사용합니다. Chamber는 PVD 이력 또는 시간 모델에 근거합니다.";
    groups("ixGroups", dim);
    boxes("ixToolBoxes", dim);
    $("ixDriftCard").hidden = !report.chart || !tools.length;
    if (!$("ixDriftCard").hidden) drift();
    grid(
      "ixTrace",
      report.rows.map((w) => ({
        UID: w.uid,
        Lot: w.lot,
        값: formatted(w),
        "공정 장비": w.source_tool,
        "공정 Chamber": w.source_chamber,
        "공정 Recipe": w.source_recipe,
        "공정 근거": w.source_basis,
        "공정 누적": w.source_age,
        "공정 편차 (%)":w.source_offset_pct?.toFixed(4),
        "공정 이상":w.source_excursion,
        "직전 PM 종료": fabStamp(w.source_last_pm),
        "계측 장비": w.tool,
        "계측 Chamber": w.chamber,
        "계측 Recipe": w.recipe,
        "계측 근거": w.basis,
        "계측 누적": w.age,
        "계측 편차 (%)":w.offset_pct?.toFixed(4),
        "계측 이상":w.excursion,
        "직전 계측 PM": fabStamp(w.last_pm),
        "공정 작업": w.source_job,
        "계측 작업": w.job,
        실험: w.experiments.join(", "),
      })),
      detail,
    );
  }
  function drift() {
    const prefix = $("ixDimension").value.startsWith("source_")
      ? "source_"
      : "";
    const colors = [teal, navy, amber, "#885095", red];
    const points = [];
    report.rows.forEach((w, i) => {
      if (
        w[prefix + "tool"] !== $("ixDriftTool").value ||
        w[prefix + "age"] == null ||
        w.mean == null
      )
        return;
      const pm = w[prefix + "pm"];
      points.push({
        x: w[prefix + "age"],
        y: w.mean,
        index: i,
        color: colors[pm % colors.length],
        group: pm ? "PM " + pm + "회 후" : "첫 PM 전",
      });
    });
    series(
      "ixDrift",
      points.map((p) => p.y),
      [],
      points,
    );
    const n = points.length,
      mx = points.reduce((s, p) => s + p.x, 0) / n,
      my = points.reduce((s, p) => s + p.y, 0) / n;
    const xy = points.reduce((s, p) => s + (p.x - mx) * (p.y - my), 0),
      xx = points.reduce((s, p) => s + (p.x - mx) ** 2, 0),
      yy = points.reduce((s, p) => s + (p.y - my) ** 2, 0);
    const ok =
      n >= 3 &&
      new Set(points.map((p) => p.x)).size > 1 &&
      new Set(points.map((p) => p.y)).size > 1;
    $("ixDriftInfo").textContent =
      "유효 방문 " +
      n +
      "회 · " +
      (ok
        ? "기울기 " +
          number(xy / xx) +
          " " +
          report.unit +
          "/장 · Pearson r " +
          number(xy / Math.sqrt(xx * yy))
        : "기울기와 상관계수에는 방문 3회 이상과 양축 변동이 필요합니다.");
    if (new Set(points.map((p) => p.group)).size < 2)
      $("ixDriftInfo").textContent +=
        " · PM 전후 비교에는 같은 장비의 두 구간 이상이 필요합니다.";
    const legend = $("ixDrift").querySelector(".ixLegend");
    if (legend)
      for (const [name, color] of new Map(
        points.map((p) => [p.group, p.color]),
      )) {
        const tag = el("span", name);
        const g = svg(tag, "svg", { width: 16, height: 12 });
        svg(g, "circle", { cx: 8, cy: 6, r: 5, fill: color });
        tag.prepend(g);
        legend.append(tag);
      }
  }
  $("ixDriftTool").onchange = drift;
  $("ixDimension").onchange = toolPane;
  return { reset, render };
})();
