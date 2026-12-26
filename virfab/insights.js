"use strict";

(() => {
  const panel = $("yiPanel");
  const metrics = {
    yield_pct: "수율 (%)",
    vth_V: "Vth (V)",
    ion_uA: "Ion (µA)",
    ss_mVdec: "SS (mV/dec)",
    ioff_pA: "Ioff (pA)",
    ig_pA: "Ig (pA)",
  };
  const fields = Object.keys(metrics).slice(1);
  const tabs = {
    trend: "yiTrend",
    fail: "yiFail",
    inline: "yiInline",
    tool: "yiTool",
    effect: "yiEffect",
    lab: "yiLab",
    audit: "yiAudit",
  };
  const reasonName = (k) =>
    ({
      VTH: "Vth",
      ION: "Ion",
      IOFF: "Ioff",
      SS: "SS",
      IG: "Ig",
      OTHER: "기타",
    })[k] ?? k;
  const fmt = (v, d = 3) =>
    v == null ? "—" : v.toLocaleString("ko-KR", { maximumFractionDigits: d });
  const pct = (v) => (v == null ? "—" : fmt(v) + "%");
  const delta = (v) => (v == null ? "—" : (v > 0 ? "+" : "") + fmt(v, 5));
  const stepLabel = (k) => k + " · " + master.steps[k].action_ko;
  const endpoint = () => "runs/" + encodeURIComponent(run) + "/yield-insights";
  const titles = Object.entries(metrics);
  choices("yiSeries", titles);
  choices("yiMetric", titles);
  choices("yiCause", [
    ["", "최대 손실 항목"],
    ...["SS", "VTH", "ION", "IOFF", "IG", "OTHER"].map((k) => [
      k,
      reasonName(k),
    ]),
  ]);
  let report,
    serial = 0,
    selected = "",
    view = "trend",
    url;
  const block = (id, rows, empty, scope = "") => {
    if (!rows.length) {
      $(id).textContent = empty || "표시할 데이터가 없습니다.";
      return;
    }
    table(id, rows, Object.keys(rows[0]), scope);
  };
  const stats = (r) =>
    Object.fromEntries(fields.map((k) => [metrics[k], fmt(r[k], 5)]));
  const spec = () =>
    Object.fromEntries(fields.map((k) => [metrics[k], report.spec[k]]));
  const counts = (r) => ({
    Wafer: fmt(r.wafers),
    "유효 Die": fmt(r.valid),
    PASS: fmt(r.passed),
    FAIL: fmt(r.failed),
    HOLD: fmt(r.held),
  });
  function linkCells(id, col, fn) {
    $(id)
      .querySelectorAll("tbody tr")
      .forEach((tr, i) => {
        const b = node("button", tr.cells[col].textContent);
        b.type = "button";
        b.onclick = () => fn(i);
        tr.cells[col].replaceChildren(b);
      });
  }

  function tab(name) {
    view = name;
    for (const [k, id] of Object.entries(tabs)) $(id).hidden = k !== name;
    for (const b of $("yiTabs").children)
      b.setAttribute("aria-pressed", String(b.dataset.yi === name));
    if (!report) return;
    if (name === "lab" || name === "audit") {
      improvementView.open(report);
      return;
    }
    ({ trend, fail, inline: joined, tool: equipment, effect })[name]();
  }
  for (const b of $("yiTabs").children) b.onclick = () => tab(b.dataset.yi);
  function summary() {
    const r = report.totals,
      main = report.reasons[0];
    $("yiKpis").replaceChildren(
      ...[
        ["수율", pct(r.yield_pct)],
        ["공개 Lot / Wafer", r.lots + " / " + r.wafers],
        ["유효 Die", fmt(r.valid)],
        ["FAIL", fmt(r.failed)],
        ["HOLD", fmt(r.held)],
        [
          "최대 손실",
          r.failed
            ? reasonName(main.reason) + " · " + fmt(main.loss_pp) + "%p"
            : "—",
        ],
      ].map(([title, text]) => {
        const box = node("div", "");
        box.append(node("small", title), node("strong", text));
        return box;
      }),
    );
    tab(view);
  }
  const label = (type, r) =>
    type === "lot"
      ? r.bucket
      : type === "week"
        ? r.bucket * 7 + "~" + (r.bucket * 7 + 6) + "일"
        : r.bucket + "일";
  function trend() {
    const type = $("yiGroup").value,
      series = $("yiSeries").value;
    const items = report.trends[type];
    chart(items, type, series);
    const rows = items.map((r) => ({
      구간: label(type, r),
      수율: pct(r.yield_pct),
      "증감 (%p)": delta(r.delta_pp),
      ...counts(r),
      ...stats(r),
      "마지막 공개": fabStamp(r.last_ms),
    }));
    block("yiTrendRows", rows, null, type);
    if (type === "lot")
      linkCells("yiTrendRows", 0, (i) => {
        $("yiLot").value = items[i].bucket;
        load();
      });
  }
  function chart(items, type, series) {
    const host = $("yiPlot");
    host.replaceChildren();
    const data = items.map((r) => r[series]),
      nums = data.filter((x) => x != null);
    if (!nums.length) {
      host.textContent = "유효한 수치가 없습니다.";
      return;
    }
    const lo = series === "yield_pct" ? 0 : Math.min(...nums),
      hi = series === "yield_pct" ? 100 : Math.max(...nums);
    const pad = hi === lo ? Math.max(0.001, Math.abs(hi) * 0.02) : 0;
    const bottom = lo - pad,
      top = hi + pad;
    const width = Math.max(900, items.length * 74 + 96),
      last = width - 42;
    const x = (i) =>
      items.length > 1
        ? 84 + (i * (last - 84)) / (items.length - 1)
        : width / 2;
    const y = (v) => 20 + (114 * (top - v)) / (top - bottom);
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 " + width + " 172");
    svg.setAttribute("width", width);
    svg.setAttribute("aria-label", metrics[series] + " 추이");
    svg.setAttribute("role", "img");
    function mark(tag, attrs, text) {
      const el = document.createElementNS(svg.namespaceURI, tag);
      for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
      if (text != null) el.textContent = text;
      svg.append(el);
      return el;
    }
    for (let n = 0; n <= 4; n++) {
      const v = bottom + ((top - bottom) * n) / 4,
        yy = y(v);
      mark("line", {
        x1: 76,
        x2: width - 12,
        y1: yy,
        y2: yy,
        stroke: "#d5e5ea",
      });
      mark("text", { x: 68, y: yy + 4, "text-anchor": "end" }, fmt(v, 5));
    }
    data.forEach((v, i) => {
      const title = label(type, items[i]);
      mark(
        "text",
        { x: x(i), y: 158, "text-anchor": "middle" },
        title.length > 10 ? title.slice(0, 8) + "…" : title,
      );
      if (v == null) return;
      const prev = data[i - 1];
      if (
        prev != null &&
        (type === "lot" || items[i].bucket === items[i - 1].bucket + 1)
      )
        mark("line", {
          x1: x(i - 1),
          x2: x(i),
          y1: y(prev),
          y2: y(v),
          stroke: "#06786e",
          "stroke-width": 2.8,
        });
      const dot = mark("circle", {
        cx: x(i),
        cy: y(v),
        r: 4.8,
        fill: "#06786e",
        stroke: "white",
      });
      const tip = document.createElementNS(svg.namespaceURI, "title");
      tip.textContent = title + " · " + metrics[series] + " " + fmt(v, 5);
      dot.append(tip);
    });
    host.append(svg);
  }
  $("yiGroup").onchange = $("yiSeries").onchange = trend;

  function fail() {
    const f = report.filters,
      reason = reasonName(f.reason);
    block(
      "yiReasons",
      report.reasons.map((r) => ({
        항목: reasonName(r.reason),
        "불량 Die": fmt(r.count),
        단독: fmt(r.single),
        다중: fmt(r.shared),
        "손실 비중": pct(r.share_pct),
        "수율 손실 (%p)": fmt(r.loss_pp, 5),
      })),
    );
    linkCells("yiReasons", 0, (i) => {
      $("yiCause").value = report.reasons[i].reason;
      load();
    });
    $("yiCauseTitle").textContent =
      reason + " 불량률 차이가 큰 공정 후보 · 실제 Recipe 비교";
    block(
      "yiCandidates",
      report.candidates.map((r) => ({
        공정: stepLabel(r.step),
        "낮은 조건": r.low,
        "장수 A": r.low_n,
        "불량률 A": pct(r.low_pct),
        "높은 조건": r.high,
        "장수 B": r.high_n,
        "불량률 B": pct(r.high_pct),
        "차이 (%p)": fmt(r.gap_pp),
      })),
      "같은 Step에서 비교할 수 있는 서로 다른 Recipe가 없습니다.",
    );
    linkCells("yiCandidates", 0, (i) => {
      $("yiStep").value = report.candidates[i].step;
      view = "effect";
      load();
    });
    block(
      "yiRelations",
      report.correlations
        .filter((r) => r.n)
        .map((r) => ({
          계측: r.field + " (" + r.unit + ")",
          Step: r.step,
          "선행 공정": r.source,
          장수: r.n,
          [reason + " 불량률 r"]: fmt(r.r_failure, 4),
          ["전기 특성 r · " + metrics[r.electrical]]: fmt(r.r_value, 4),
          "유효 쌍": r.n_value,
          ["비교 r · " + metrics[f.metric]]: fmt(r.r_metric, 4),
          "비교 쌍": r.n_metric,
        })),
      "M23과 연결된 유효 Inline 계측값이 없습니다.",
    );
    linkCells("yiRelations", 0, (i) => {
      $("yiMeasure").value = report.correlations.filter((r) => r.n)[i].step;
      tab("inline");
    });
  }
  function joined() {
    const field = $("yiMeasure").value,
      term = $("yiFind").value.trim().toLowerCase();
    const items = report.wafers.filter((w) =>
      (w.lot + " " + w.uid).toLowerCase().includes(term),
    );
    const keys = report.correlations
      .filter((r) => !field || r.step === field)
      .sort((a, b) => a.step.localeCompare(b.step));
    const rows = items.map((w) => ({
      Lot: w.lot,
      UID: w.uid,
      수율: pct(w.yield_pct),
      "유효 Die": fmt(w.valid),
      "불량 Die": fmt(w.failed),
      ...Object.fromEntries(
        keys.map((r) => [
          r.step + " " + r.field + " (" + r.unit + ")",
          fmt(w.inline[r.field], 5),
        ]),
      ),
      ...stats(w),
      "분석 공정 장비": w.tool,
      Recipe: w.recipe,
      공개: fabStamp(w.published_ms),
    }));
    block("yiJoined", rows, "일치하는 Wafer가 없습니다.", field);
    linkCells("yiJoined", 1, (i) => trace(items[i]));
    trace(items.find((w) => w.uid === selected) ?? items[0]);
  }
  const condition = (key) =>
    master.variants[key] ? conditionName(master.variants[key], true) : key;
  function trace(w) {
    const host = $("yiTrace");
    host.replaceChildren();
    if (!w) return;
    selected = w.uid;
    const f = report.filters;
    host.append(
      node(
        "strong",
        w.uid +
          " · " +
          f.step +
          " · " +
          (w.tool || "방문 없음") +
          " · " +
          (w.recipe || "—"),
      ),
      node(
        "small",
        "Job " +
          (w.job || "—") +
          " · EPS " +
          (w.eps || "—") +
          " · M23 " +
          w.sample +
          " · 실험 " +
          (w.experiments.join(", ") || "없음"),
      ),
      node(
        "small",
        "기준과 다른 조건 · " +
          (Object.entries(w.changes)
            .map(([k, v]) => k + " " + condition(v))
            .join(" / ") || "없음"),
      ),
      node(
        "small",
        "계측 출처 · " +
          (Object.entries(w.sources)
            .filter(
              ([k]) => !$("yiMeasure").value || $("yiMeasure").value === k,
            )
            .map(([k, v]) => k + " " + v.tool + " " + v.samples.join(", "))
            .join(" / ") || "없음"),
      ),
    );
    function rawButton(title, lot, sample) {
      const b = node("button", title);
      b.onclick = async () => {
        const scope = run;
        $("filterLot").value = lot;
        $("filterUid").value = w.uid;
        $("asof").value = report.as_of_ms;
        $("resultExp").value = "";
        const context = filter();
        panel.close();
        await results();
        if (run !== scope || context !== filter()) return;
        $("sample").value = sample;
        $("sample").dispatchEvent(new Event("change"));
        $("sample").scrollIntoView({ block: "center" });
      };
      host.append(b);
    }
    rawButton("M23 원시 관측 열기", w.lot, w.sample);
    const step = $("yiMeasure").value,
      source = w.sources[step];
    if (source)
      rawButton(step + " 원시 관측 열기", source.lot, source.samples[0]);
  }
  $("yiFind").oninput = $("yiMeasure").onchange = joined;

  function equipment() {
    const f = report.filters;
    $("yiCoverage").textContent =
      stepLabel(f.step) +
      " · 방문 " +
      report.matched +
      " / " +
      report.wafers.length +
      "장";
    block(
      "yiMachines",
      report.tools.map((t) => ({
        장비: t.tool,
        수율: pct(t.yield_pct),
        Lot: t.lots,
        ...counts(t),
        [reasonName(f.reason) + " 불량률"]: pct(t.failure_pct),
        ...stats(t),
        "정비 횟수": t.pm_count,
        Recipe: t.recipes.join(", "),
      })),
      "이 공정을 거친 Wafer가 없습니다. 분석 공정을 바꿔 조회하세요.",
    );
    const field = f.metric;
    block(
      "yiServices",
      report.services.map((r) => ({
        장비: r.tool,
        "정비 종료": fabStamp(r.end_ms),
        유형: r.automatic ? "자동" : "수동",
        "이전 장수": r.before.wafers,
        "이후 장수": r.after.wafers,
        "이전 수율": pct(r.before.yield_pct),
        "이후 수율": pct(r.after.yield_pct),
        "증감 (%p)": delta(r.delta_pp),
        ["이전 " + reasonName(f.reason) + " 불량률"]: pct(r.before.failure_pct),
        ["이후 " + reasonName(f.reason) + " 불량률"]: pct(r.after.failure_pct),
        ...(field === "yield_pct"
          ? {}
          : {
              ["이전 " + metrics[field]]: fmt(r.before[field], 5),
              ["이후 " + metrics[field]]: fmt(r.after[field], 5),
            }),
        "Recipe 구성":
          !r.before.wafers || !r.after.wafers
            ? "비교 불가"
            : r.recipes_changed
              ? "변경"
              : "동일",
      })),
      "선택한 Wafer의 작업과 인접한 완료 정비 이력이 없습니다.",
    );
  }
  function effect() {
    const f = report.filters,
      b = report.base;
    $("yiBaseline").textContent =
      "기준 " +
      report.reference +
      " · " +
      b.wafers +
      "장 · 수율 " +
      pct(b.yield_pct) +
      " · " +
      metrics[f.metric] +
      " 비교";
    const conditions = [
      ...new Set([
        ...b.recipes,
        ...report.comparisons.flatMap((r) => r.recipes),
      ]),
    ].filter((k) => master.variants[k]);
    if (conditions.length)
      $("yiBaseline").append(
        node("small", conditions.map(condition).join(" / ")),
      );
    block(
      "yiEffects",
      report.comparisons.map((r) => ({
        [f.reference ? "대상 Lot" : "실행 Recipe"]: r.target,
        수율: pct(r.yield_pct),
        "증감 (%p)": delta(r.delta_pp),
        "상대 개선 (%)": delta(r.relative_pct),
        "유효 Die": fmt(r.valid),
        "기준 장수": r.n_base,
        "대상 장수": r.n_target,
        "기준 평균": fmt(r.mean_base, 5),
        "대상 평균": fmt(r.mean_target, 5),
        "평균 차이": delta(r.difference),
        "양측 p": fmt(r.p, 5),
        "p < 0.05": r.p == null ? "—" : r.p < 0.05 ? "예" : "아니요",
        "순열 검정": r.method,
        "다른 조건 차이": r.other_steps.join(", ") || "없음",
        "공정 Recipe": r.recipes.join(", ") || "—",
      })),
      "분리된 비교군이 없습니다. 다른 기준 Lot이나 조건이 다른 공정을 선택하세요.",
    );
    const entries = [
      { ...b, target: "기준 · " + report.reference },
      ...report.comparisons,
    ];
    const rows = entries.map((r) => ({
      조건: r.target,
      ...counts(r),
      ...stats(r),
    }));
    block("yiEffectMetrics", [
      {
        조건: "Die Spec",
        Wafer: "",
        "유효 Die": "",
        PASS: "",
        FAIL: "",
        HOLD: "",
        ...spec(),
      },
      ...rows,
    ]);
    $("yiMethod").textContent =
      (f.reference
        ? "기준 Lot은 같은 기간에 공개된 전체 Wafer입니다. 대상 Lot·실험 필터는 비교군에 적용합니다. "
        : "기준은 선택한 공정의 POR입니다. 실험 필터를 쓰면 대상과 같은 Lot의 POR도 포함합니다. ") +
      "수율은 유효 Die 기준이며 상대 개선은 기준 수율이 0이면 계산하지 않습니다. 검정은 Wafer별 비교 지표 평균을 동일 가중합니다. 각 군 3장 이상이고 값에 변동이 있을 때만 양측 p를 표시합니다. p < 0.05는 탐색 기준입니다. 다중비교와 Lot 내 상관을 보정하지 않았으므로 다른 조건도 확인하세요.";
  }

  function invalidate() {
    improvementView.reset();
    serial++;
    $("yiBody").hidden = true;
    $("yiExport").disabled = true;
    $("yiStatus").textContent = "조건 변경 후 조회를 누르세요.";
    $("yiRun").disabled = false;
  }
  function period() {
    $("yiFromBox").hidden = $("yiToBox").hidden =
      $("yiPeriod").value !== "custom";
  }
  async function load() {
    improvementView.reset();
    const id = ++serial,
      scope = run;
    $("yiRun").disabled = $("yiExport").disabled = true;
    $("yiStatus").textContent = "공개된 M23과 Inline 계측값을 연결하는 중…";
    $("yiBody").hidden = true;
    try {
      const q = new URLSearchParams();
      for (const [id, key] of [
        ["yiLot", "lot"],
        ["yiExperiment", "experiment"],
        ["yiStep", "step"],
        ["yiMetric", "metric"],
        ["yiCause", "reason"],
        ["yiRef", "reference"],
      ])
        if ($(id).value) q.set(key, $(id).value);
      const range = $("yiPeriod").value;
      if (range === "custom") {
        q.set("start", $("yiFrom").value || 0);
        if ($("yiTo").value) q.set("as_of", $("yiTo").value);
      } else if (+range) {
        q.set("start", Math.max(0, state.ms - 86400000 * +range));
        q.set("as_of", state.ms);
      }
      const next = await query("yield-insights?" + q);
      if (id !== serial || scope !== run || !panel.open) return;
      report = next;
      url = endpoint() + ".xlsx?" + new URLSearchParams(next.filters);
      const f = report.filters;
      $("yiStatus").textContent =
        scope +
        " · " +
        fabStamp(f.start) +
        " ~ " +
        fabStamp(f.as_of) +
        " · " +
        reasonName(f.reason) +
        " · " +
        (report.wafers.length
          ? "조회 시점 고정"
          : "공개된 M23 결과가 없습니다.");
      $("yiBody").hidden = false;
      $("yiExport").disabled = !report.wafers.length;
      summary();
    } catch (e) {
      if (id === serial)
        $("yiStatus").textContent =
          "조회 실패 · " +
          ({
            INVALID_WINDOW: "시작과 종료 시각을 확인하세요.",
            FUTURE_DATA: "현재 가상 시각 이후는 조회할 수 없습니다.",
          }[e.message] || e.message);
    } finally {
      if (id === serial) $("yiRun").disabled = false;
    }
  }
  $("yiOpen").onclick = () => {
    selected = "";
    view = "trend";
    report = null;
    $("yiForm").reset();
    const lots = Object.keys(state.lots)
      .sort()
      .map((k) => [k, k]);
    choices("yiLot", [["", "전체 Lot"], ...lots]);
    choices("yiRef", [["", "공정 POR"], ...lots]);
    choices("yiExperiment", [
      ["", "전체 실험 포함"],
      ...values(state.experiments)
        .filter((e) => ["ISSUED", "REFERENCED"].includes(e.status))
        .map((e) => [e.id, e.id + " · " + e.title]),
    ]);
    choices(
      "yiStep",
      Object.keys(master.steps)
        .sort()
        .map((k) => [k, stepLabel(k)]),
    );
    choices("yiMeasure", [
      ["", "전체 계측"],
      ...Object.keys(master.inline).map((k) => [k, stepLabel(k)]),
    ]);
    $("yiStep").value = "M21.01";
    $("yiRef").value = "";
    const lot = $("filterLot").value.trim();
    if (lot && !state.lots[lot]) $("yiLot").add(new Option(lot, lot));
    $("yiLot").value = lot;
    $("yiExperiment").value = $("resultExp").value;
    $("yiFind").value = "";
    $("yiMeasure").value = "";
    $("yiSeries").value = "yield_pct";
    $("yiGroup").value = "day";
    $("yiTo").value = $("asof").value;
    if ($("yiTo").value) $("yiPeriod").value = "custom";
    period();
    panel.showModal();
    panel.scrollTop = 0;
    return load();
  };
  $("yiForm").oninput = () => {
    period();
    invalidate();
  };
  $("yiForm").onsubmit = (e) => {
    e.preventDefault();
    load();
  };
  $("yiClose").onclick = () => panel.close();
  panel.onclose = () => {
    serial++;
    report = null;
    improvementView.reset();
  };
  $("yiExport").onclick = async () => {
    const id = serial,
      scope = run;
    $("yiExport").disabled = true;
    try {
      const blob = await api(url);
      if (id !== serial || run !== scope) return;
      const a = node("a", "");
      a.href = URL.createObjectURL(blob);
      a.download = scope + "_" + report.as_of_ms + "ms_yield.xlsx";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    } catch (e) {
      if (id === serial)
        $("yiStatus").textContent = "Excel 저장 실패 · " + e.message;
    } finally {
      if (id === serial) $("yiExport").disabled = false;
    }
  };
})();
