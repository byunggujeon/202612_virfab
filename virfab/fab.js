"use strict";

function configurePM(asset) {
  const rule = asset.auto_pm,
    preset = master.pm_defaults[asset.id],
    limit = $("pmLimit"),
    duration = $("pmMinutes");
  // Don't overwrite an unfinished edit on a clock refresh.
  const key = JSON.stringify([run, asset.id, rule]);
  if (limit.dataset.context !== key) {
    limit.dataset.context = key;
    limit.max = preset.maximum;
    limit.value = rule.limit_wafers;
    duration.value = rule.duration_min;
  }
  limit.disabled = duration.disabled = !can("SET_AUTO_PM");
  $("pmHint").textContent =
    "종류별 기본값 " +
    preset.limit_wafers +
    "장 · " +
    preset.duration_min +
    "분 / 허용 범위 25~" +
    preset.maximum.toLocaleString() +
    "장 · 1~1,440분";
  action("pmApply", "SET_AUTO_PM", () => {
    if (limit.reportValidity() && duration.reportValidity()) {
      return change("SET_AUTO_PM", asset, {
        enabled: rule.enabled,
        limit_wafers: +limit.value,
        duration_min: +duration.value,
      });
    }
  });
  action("pmReset", "SET_AUTO_PM", () => {
    limit.dataset.context = "";
    return change("SET_AUTO_PM", asset, { enabled: rule.enabled, reset: true });
  });
}

(() => {
  const panel = $("fabPanel");
  let report,
    selection,
    serial = 0;
  const hours = (n) => (n == null ? "—" : (n / 3600000).toFixed(2));
  const minutes = (n) => (n == null ? "—" : (n / 60000).toFixed(1));
  const percent = (n) => (n == null ? "—" : (100 * n).toFixed(1) + "%");
  const count = (n) => n.toLocaleString("ko-KR");
  function selectView(id) {
    for (const [btn, area] of [
      ["fabDaily", "fabTrend"],
      ["fabBottleneck", "fabTools"],
      ["fabPorts", "fabStorage"],
    ]) {
      $(btn).setAttribute("aria-pressed", String(id === btn));
      $(area).hidden = id !== btn;
    }
  }

  function indicator(title, value, field) {
    const card = node("div", "");
    card.append(node("small", title), node("strong", value));
    const series = node("div", "");
    series.className = "fabSpark";
    const peak = Math.max(1, ...report.days.map((d) => d[field] ?? 0));
    for (const d of report.days) {
      const mark = node("span", "");
      const label =
        field === "cycle_ms"
          ? hours(d[field])
          : field === "wph"
            ? d[field]?.toFixed(2)
            : d[field];
      mark.title = d.day + "일 · " + title + " " + (label ?? "—");
      mark.style.height = (100 * (d[field] ?? 0)) / peak + "%";
      series.append(mark);
    }
    card.append(series);
    return card;
  }

  function overview() {
    const r = report;
    $("fabKPIs").replaceChildren(
      indicator("제조 투입 (장)", count(r.input_wafers), "input_wafers"),
      indicator("Fab Out (장)", count(r.fab_out), "fab_out"),
      indicator("현재 WIP (장)", count(r.wip), "wip"),
      indicator("평균 CT (시간)", hours(r.cycle_ms), "cycle_ms"),
      indicator("생산성 (WPH)", r.wph?.toFixed(2) ?? "—", "wph"),
      indicator("전기검사 완료 (장)", count(r.tested), "tested"),
    );
    $("fabSummary").textContent =
      "기초 재공 " +
      count(r.opening) +
      "장 · 마지막 날은 조회 시각까지 집계합니다." +
      (r.estimated_lots.length
        ? " 기존 운전 " +
          r.estimated_lots.length +
          "개 Lot의 투입 시각은 첫 작업 시작 시각으로 추정했습니다."
        : "");
    const rows = r.days.map((d, i) => ({
      "가상 일자": d.day + "일" + (i === r.days.length - 1 ? " · 진행 중" : ""),
      "투입 Lot": d.input_lots,
      "투입 (장)": d.input_wafers,
      "출고 Lot": d.out_lots,
      "Fab Out (장)": d.fab_out,
      "폐기 (장)": d.scrapped,
      "WIP (장)": d.wip,
      "CT (시간)": hours(d.cycle_ms),
      WPH: d.wph?.toFixed(2),
      "검사 완료 (장)": d.tested,
    }));
    table(
      "fabDaysTable",
      rows.reverse(),
      Object.keys(rows[0]),
      $("fabDays").value,
    );
    $("fabRelief").textContent =
      "현재 Port 만석 대기 " +
      r.port_waits +
      " Lot · 기간 중 Stocker 자동 우회 완료 " +
      r.detours +
      "회";
    table(
      "fabStores",
      r.stockers.map((v) => ({
        Stocker: v.id,
        "점유·예약": v.capacity - v.free,
        여유: v.free,
        전체: v.capacity,
        Lot: v.lots.join(", ") || "—",
      })),
      ["Stocker", "점유·예약", "여유", "전체", "Lot"],
    );
    const full = new Map();
    for (const t of r.tools)
      for (const q of t.queue) {
        if (q.wait !== "PORT_FULL") continue;
        if (!full.has(q.lot))
          full.set(q.lot, {
            Lot: q.lot,
            공정: q.step,
            현재: q.location,
            목적지: [],
            "대기 (분)": minutes(q.wait_ms),
          });
        full.get(q.lot).목적지.push(t.tool);
      }
    table(
      "fabBlocked",
      [...full.values()].map((row) => ({
        ...row,
        목적지: row.목적지.join(", "),
      })),
      ["Lot", "공정", "현재", "목적지", "대기 (분)"],
    );
    ranking();
  }

  function detail(t) {
    selection = t?.tool;
    $("fabManage").hidden = !t;
    $("fabSelected").textContent = t
      ? t.tool +
        " · " +
        t.status +
        " · 누적 " +
        t.age +
        " / " +
        t.auto_pm.limit_wafers +
        "장 · 자동 정비 " +
        (t.auto_pm.enabled ? t.auto_pm.duration_min + "분" : "해제") +
        (t.pm_end_ms != null ? " · 정비 종료 " + fabStamp(t.pm_end_ms) : "")
      : "";
    table(
      "fabQueue",
      (t?.queue ?? []).map((q) => ({
        Lot: q.lot,
        Step: q.step,
        위치: q.location,
        "대기 (분)": minutes(q.wait_ms),
        "대기 사유": waits[q.wait] || q.wait,
        "후보 수": q.choices,
      })),
      ["Lot", "Step", "위치", "대기 (분)", "대기 사유", "후보 수"],
      selection,
    );
    for (const b of $("fabRanking").querySelectorAll("button"))
      b.setAttribute("aria-pressed", String(b.textContent === selection));
  }

  function ranking() {
    if (!report) return;
    const metric = $("fabRank").value,
      term = $("fabFind").value.trim().toUpperCase();
    const tools = report.tools
      .filter(
        (t) =>
          (!$("fabBusy").checked || t.queue.length) &&
          t.tool.toUpperCase().includes(term),
      )
      .sort((a, b) => (b[metric] ?? -1) - (a[metric] ?? -1));
    const rows = tools.map((t, i) => ({
      순위: i + 1,
      장비: t.tool,
      상태: t.status,
      "대기 Lot": t.queue.length,
      "현재 누적 (분)": minutes(t.current_wait_ms),
      "평균 대기 (분)": minutes(t.mean_wait_ms),
      가동률: percent(t.utilization),
      점유율: percent(t.occupancy),
      "Port 여유": t.free + " / " + t.ports,
      착수: t.starts,
      "정비 (분)": minutes(t.service_ms),
      "자동 정비 (회)": t.services,
    }));
    table("fabRanking", rows, rows.length ? Object.keys(rows[0]) : [], [
      metric,
      term,
      $("fabBusy").checked,
    ]);
    $("fabRanking")
      .querySelectorAll("tbody tr")
      .forEach((tr, i) => {
        const b = node("button", tools[i].tool);
        b.onclick = () => detail(tools[i]);
        tr.cells[1].replaceChildren(b);
      });
    detail(tools.find((t) => t.tool === selection) ?? tools[0]);
  }

  async function load() {
    const id = ++serial,
      scope = run;
    $("fabTime").textContent = "집계 중…";
    $("fabBody").inert = true;
    $("fabRefresh").disabled = true;
    try {
      const next = await query("fab?days=" + $("fabDays").value);
      if (id !== serial || scope !== run || !panel.open) return;
      report = next;
      overview();
      $("fabBody").hidden = false;
      $("fabTime").textContent =
        scope +
        " · " +
        fabStamp(next.from_ms) +
        " ~ " +
        fabStamp(next.as_of_ms) +
        " · 조회 시각 고정";
    } catch (e) {
      if (id === serial) {
        $("fabTime").textContent = "집계 실패 · " + e.message;
        $("fabBody").hidden = true;
      }
    } finally {
      if (id === serial) {
        $("fabRefresh").disabled = false;
        $("fabBody").inert = false;
      }
    }
  }
  $("fabOpen").onclick = () => {
    panel.scrollTop = 0;
    report = selection = null;
    $("fabFind").value = "";
    $("fabRank").selectedIndex = 0;
    $("fabBusy").checked = false;
    $("fabBody").hidden = true;
    selectView("fabDaily");
    panel.showModal();
    return load();
  };
  $("fabClose").onclick = () => panel.close();
  $("fabRefresh").onclick = $("fabDays").onchange = load;
  $("fabFind").oninput =
    $("fabBusy").onchange =
    $("fabRank").onchange =
      ranking;
  for (const id of ["fabDaily", "fabBottleneck", "fabPorts"])
    $(id).onclick = () => selectView(id);
  $("fabManage").onclick = () => {
    if (!selection) return;
    panel.close();
    $("tool").value = selection;
    page(4);
  };
})();
