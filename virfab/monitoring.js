"use strict";
let activeReport = null,
  savedReports = [],
  planCounts = null,
  resultContext = "";
const statNumber = (v) =>
  v == null ? "—" : Number(v.toPrecision(5)).toString();
const useRatio = (v) => (100 * v).toFixed(2) + "%";
function resetMonitoring() {
  for (const id of ["fabUse", "unit", "branch", "coverage", "stats"])
    $(id + "Panel").open = false;
  for (const id of [
    "fabUseRows",
    "unitRows",
    "unitIntervals",
    "unitCount",
    "fabUseStatus",
    "unitStatus",
    "checkList",
    "checkPreview",
    "checkLots",
    "checkTools",
    "coverageRows",
    "coverageSummary",
    "statsList",
  ])
    $(id).replaceChildren();
  for (const id of ["fabUseFrom", "unitFrom"]) $(id).value = 0;
  for (const id of [
    "fabUseTo",
    "unitTo",
    "checkName",
    "checkNote",
    "untilMs",
    "branchName",
    "statsName",
  ])
    $(id).value = "";
  $("missingOnly").checked = false;
  savedReports = [];
  planCounts = null;
  resultContext = "";
  clearStats();
}
function monitoringControls() {
  const paused = state.status === "PAUSED";
  $("parentInfo").textContent =
    (state.parent_run
      ? "원본 " +
        state.parent_run +
        " · " +
        state.checkpoint_id +
        " · " +
        state.parent_ms +
        " ms"
      : "최초 운전") +
    " · 현재 " +
    state.ms +
    " ms";
  $("checkControls").hidden = !can("CHECKPOINT");
  action(
    "goTime",
    "ADVANCE",
    () => change("ADVANCE", state, { until: +$("untilMs").value }, true),
    paused,
  );
  action(
    "closeRun",
    "CLOSE",
    () => {
      if (
        confirm(
          run + " 운전을 종료하면 다시 진행할 수 없습니다. 종료하시겠습니까?",
        )
      )
        return change("CLOSE", state, {}, true);
    },
    paused,
  );
  action(
    "makeCheck",
    "CHECKPOINT",
    async () => {
      const key = $("checkName").value.trim(),
        scope = run;
      if (!key) throw Error("복구 지점 ID를 입력하세요.");
      await send(
        "CHECKPOINT",
        state,
        { checkpoint_id: key },
        false,
        $("checkNote").value.trim() || "정지 시점 저장",
      );
      if (scope === run) {
        await refresh();
        await refreshChecks(key);
      }
    },
    paused,
  );
  action(
    "forkRun",
    "FORK",
    async () => {
      const new_id = $("branchName").value.trim(),
        checkpoint_id = $("checkList").value,
        scope = run;
      if (!new_id || !checkpoint_id)
        throw Error("복구 지점과 새 운전 ID를 지정하세요.");
      await send(
        "FORK",
        state,
        { checkpoint_id, new_id },
        false,
        checkpoint_id + " → " + new_id,
      );
      if (scope === run) await connect(new_id);
    },
    paused,
  );
}
$("branchPanel").ontoggle = () => {
  if ($("branchPanel").open && can("CHECKPOINT")) return refreshChecks();
};
async function refreshChecks(preferred) {
  const scope = run,
    { items } = await query("checkpoints");
  if (scope !== run) return;
  choices(
    "checkList",
    items.map((r) => [
      r.id,
      r.id + " · " + r.ms + " ms · " + r.actor + " · " + r.reason,
    ]),
  );
  if (preferred) $("checkList").value = preferred;
  await previewCheck();
}
$("checkList").onchange = previewCheck;
async function previewCheck() {
  const scope = run,
    key = $("checkList").value;
  $("checkLots").replaceChildren();
  $("checkTools").replaceChildren();
  $("checkPreview").textContent = key
    ? "저장된 상태 확인 중…"
    : "저장한 복구 지점이 없습니다.";
  if (!key) return;
  const s = await query("checkpoints?id=" + encodeURIComponent(key));
  if (scope !== run || $("checkList").value !== key) return;
  $("checkPreview").textContent =
    "저장 시각 " +
    s.ms +
    " ms · 사건 " +
    s.watermark +
    "번 · 관측 " +
    s.publications.length +
    "묶음 · 다음 사건 " +
    (s.next_ms ?? "없음");
  table(
    "checkLots",
    values(s.lots).map((l) => ({
      Lot: l.id,
      장수: l.qty,
      상태: l.state,
      위치: l.location,
      대기: l.wait,
      보류: l.holds.join(", "),
    })),
    ["Lot", "장수", "상태", "위치", "대기", "보류"],
  );
  table(
    "checkTools",
    values(s.equipment)
      .filter((t) => t.job || t.status !== "IDLE")
      .map((t) => ({ 장비: t.id, 상태: t.status, 작업: t.job })),
    ["장비", "상태", "작업"],
  );
}
for (const prefix of ["fabUse", "unit"]) {
  $(prefix + "Load").onclick = () => loadUsage(prefix);
  $(prefix + "Panel").ontoggle = () => {
    if ($(prefix + "Panel").open) return loadUsage(prefix);
  };
}
async function loadUsage(prefix, offset = 0, windowEnd) {
  const detail = prefix === "unit",
    scope = run,
    tool = $("tool").value,
    from = +$(prefix + "From").value,
    to = windowEnd ?? +($(prefix + "To").value || state.ms);
  const label = $(prefix + "Status");
  $(prefix + "Panel").dataset.tool = tool;
  $(prefix + "Rows").replaceChildren();
  if (detail) {
    $("unitIntervals").replaceChildren();
    $("unitCount").textContent = "";
    $("unitPrev").disabled = $("unitNext").disabled = true;
  }
  if (!(from >= 0 && from < to && to <= state.ms)) {
    label.textContent = state.ms
      ? "시작과 종료를 현재 가상 시각 안에서 지정하세요."
      : "운전을 진행하면 집계할 수 있습니다.";
    return;
  }
  const q = new URLSearchParams({ from_ms: from, to_ms: to, after: offset });
  if (detail) q.set("tool", tool);
  label.textContent = "집계 중…";
  const r = await query("utilization?" + q);
  if (scope !== run || (detail && tool !== $("tool").value)) return;
  label.textContent = (detail ? tool + " · " : "") + from + " ~ " + to + " ms";
  if (detail) {
    const item = r.items[0];
    label.textContent +=
      " · 가동률 " +
      useRatio(item.utilization) +
      " · 점유율 " +
      useRatio(item.occupancy);
    table(
      "unitRows",
      item.units.map((v) => ({
        Unit: v.unit,
        "가공 ms": v.run_ms,
        "점유 ms": v.busy_ms,
        가동률: useRatio(v.utilization),
        점유율: useRatio(v.occupancy),
      })),
      ["Unit", "가공 ms", "점유 ms", "가동률", "점유율"],
    );
    table(
      "unitIntervals",
      r.intervals.map((v) => ({
        Unit: v.unit,
        동작: v.op,
        작업: v.job,
        UID: v.uid,
        시작: v.start_ms,
        종료: v.end_ms,
        구분: v.process ? "가공" : "점유",
      })),
      ["Unit", "동작", "작업", "UID", "시작", "종료", "구분"],
    );
    $("unitCount").textContent = r.total
      ? offset + 1 + "~" + (offset + r.intervals.length) + " / " + r.total
      : "0건";
    $("unitPrev").disabled = !offset;
    $("unitNext").disabled = offset + 200 >= r.total;
    $("unitPrev").onclick = () => loadUsage(prefix, offset - 200, to);
    $("unitNext").onclick = () => loadUsage(prefix, offset + 200, to);
  } else {
    const list = r.items.sort((a, b) => b.occupancy - a.occupancy);
    table(
      "fabUseRows",
      list.map((v) => ({
        장비: v.tool,
        Unit: v.units.length,
        가동률: useRatio(v.utilization),
        점유율: useRatio(v.occupancy),
      })),
      ["장비", "Unit", "가동률", "점유율"],
    );
    $("fabUseRows")
      .querySelectorAll("tbody tr")
      .forEach((line, i) => {
        const open = node("button", list[i].tool);
        open.onclick = () => {
          $("tool").value = list[i].tool;
          $("unitFrom").value = from;
          $("unitTo").value = to;
          page(4);
          if ($("unitPanel").open) loadUsage("unit");
          else $("unitPanel").open = true;
          $("unitPanel").scrollIntoView({ block: "center" });
        };
        line.cells[0].replaceChildren(open);
        for (const [col, val] of [
          [2, list[i].utilization],
          [3, list[i].occupancy],
        ]) {
          const bar = node("progress", "");
          bar.max = 1;
          bar.value = val;
          line.cells[col].prepend(bar);
        }
      });
  }
}

function updateMonitoringResults(ms) {
  const context = JSON.stringify([run, filter(), ms, state.rev]);
  if (context === resultContext) return;
  resultContext = context;
  if ($("coveragePanel").open) refreshCoverage();
  if (activeReport && activeReport.context !== filter()) clearStats();
}
$("coveragePanel").ontoggle = () => {
  if ($("coveragePanel").open) return refreshCoverage();
};
$("coverageLoad").onclick = refreshCoverage;
$("missingOnly").onchange = renderCoverage;
async function refreshCoverage() {
  const scope = run,
    q = filter(),
    r = await query("coverage?" + q);
  if (scope !== run || q !== filter()) return;
  planCounts = r;
  renderCoverage();
}
function renderCoverage() {
  if (!planCounts) return;
  const c = planCounts.totals;
  $("coverageSummary").textContent =
    planCounts.as_of_ms +
    " ms · " +
    (c.planned
      ? "계획 " +
        c.planned +
        " · 수신 " +
        c.received +
        " · 유효 " +
        c.valid +
        " · 시도 " +
        c.attempts +
        " · 미도착 " +
        c.missing +
        " · 재측정 대기 " +
        c.retry +
        " · 격리 " +
        c.quarantine +
        " · 판정 보류 " +
        c.held +
        " · 제외 " +
        c.excluded
      : "발행된 계측 계획이 없습니다.") +
    " · 미대상 예비 " +
    planCounts.spare_wafers +
    "장";
  const list = planCounts.items.filter(
    (r) =>
      !$("missingOnly").checked ||
      r.missing ||
      r.retry ||
      r.quarantine ||
      r.held,
  );
  table(
    "coverageRows",
    list.map((r) => ({
      작업: r.job,
      UID: r.uid,
      계획: r.planned,
      수신: r.received,
      유효: r.valid,
      미도착: r.missing,
      재측정: r.retry,
      격리: r.quarantine,
      판정보류: r.held,
      제외: r.excluded,
      근거: r.reason,
      최초EPS: r.original_eps,
    })),
    [
      "작업",
      "UID",
      "계획",
      "수신",
      "유효",
      "미도착",
      "재측정",
      "격리",
      "판정보류",
      "제외",
      "근거",
      "최초EPS",
    ],
  );
  $("coverageRows")
    .querySelectorAll("tbody tr")
    .forEach((line, i) => {
      const id = list[i].samples[0];
      if (!id) return;
      const open = node("button", list[i].uid);
      open.onclick = async () => {
        await results();
        $("sample").value = id;
        selected = 0;
        await loadSample();
        $("raw").scrollIntoView({ block: "center" });
      };
      line.cells[1].replaceChildren(open);
    });
}

const statAxes = [
  ["vth_V", "Vth (V)"],
  ["ion_uA", "Ion (µA)"],
  ["ss_mVdec", "SS (mV/dec)"],
  ["ioff_pA", "Ioff (pA)"],
  ["ig_pA", "Ig (pA)"],
];
for (const id of ["axisX", "axisY"]) choices(id, statAxes);
$("axisY").value = "ion_uA";
function clearStats() {
  activeReport = null;
  for (const id of ["statFacts", "statGrid", "statSummary", "statPoint"])
    $(id).replaceChildren();
  $("statsSave").disabled =
    $("statsExport").disabled =
    $("statRaw").hidden =
      true;
}
for (const id of ["axisX", "axisY", "timeAxis"]) $(id).onchange = clearStats;
$("statsPanel").ontoggle = () => {
  if ($("statsPanel").open) return listReports();
};
async function listReports() {
  const scope = run,
    { items } = await query("analyses");
  if (run !== scope) return;
  savedReports = items;
  choices(
    "statsList",
    items.map((r, i) => [
      String(i),
      r.id + " · v" + r.rev + " · " + r.actor + " · " + r.ms + " ms",
    ]),
  );
  $("statsOpen").disabled = !items.length;
}
$("plotStats").onclick = async () => {
  const context = filter(),
    scope = run;
  clearStats();
  if ($("axisX").value === $("axisY").value)
    throw Error("서로 다른 두 지표를 선택하세요.");
  await results();
  if (scope !== run || context !== filter()) return;
  const q = new URLSearchParams(context);
  q.set("x", $("axisX").value);
  q.set("y", $("axisY").value);
  q.set("time", $("timeAxis").value);
  const report = await query("statistics?" + q);
  if (
    run === scope &&
    context === filter() &&
    report.x === $("axisX").value &&
    report.y === $("axisY").value &&
    report.time === $("timeAxis").value
  )
    drawStatistics(report);
};
$("statsSave").onclick = async () => {
  const id = $("statsName").value.trim(),
    scope = run;
  if (!id) throw Error("분석 ID를 입력하세요.");
  const { as_of_ms, filters, metric_rev } = activeReport.report;
  const rev = savedReports.find((r) => r.id === id)?.rev || 0;
  await send(
    "SAVE_ANALYSIS",
    { id, rev },
    { as_of: as_of_ms, filters, metric_rev },
  );
  if (run !== scope) return;
  await listReports();
  $("statsList").value = String(savedReports.findIndex((r) => r.id === id));
};
$("statsOpen").onclick = async () => {
  const scope = run,
    r = savedReports[+$("statsList").value];
  if (!r) return;
  const report = await query(
    "analyses?" + new URLSearchParams({ id: r.id, rev: r.rev }),
  );
  if (run !== scope) return;
  $("statsName").value = r.id;
  $("axisX").value = report.x;
  $("axisY").value = report.y;
  $("timeAxis").value = report.time;
  $("filterUid").value = report.filters.uid || "";
  $("filterLot").value = report.filters.lot || "";
  $("resultExp").value = report.filters.experiment || "";
  $("asof").value = report.as_of_ms;
  await results();
  if (scope === run) drawStatistics(report, r.id + " · v" + r.rev + " · ");
};
$("statsExport").onclick = () => {
  const blob = new Blob([JSON.stringify(activeReport.report, null, 2)], {
    type: "application/json",
  });
  const a = node("a", "");
  a.download = run + "-statistics.json";
  a.href = URL.createObjectURL(blob);
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
};
function drawStatistics(r, title = "") {
  clearStats();
  if (!r.trend.length) {
    $("statSummary").textContent = "선택한 범위에 공개된 M23 결과가 없습니다.";
    return;
  }
  activeReport = { context: filter(), report: r };
  $("statsSave").disabled = !can("SAVE_ANALYSIS") || state.status === "CLOSED";
  $("statsExport").disabled = false;
  const label = (k) => statAxes.find((v) => v[0] === k)[1];
  const corr =
    r.reason === "TOO_FEW"
      ? "3쌍 미만"
      : r.reason === "ZERO_VARIANCE"
        ? "분산 0"
        : statNumber(r.correlation);
  $("statSummary").textContent =
    title +
    r.as_of_ms +
    " ms · " +
    label(r.y) +
    " · 유효 쌍 " +
    r.pair_count +
    " · Pearson r " +
    corr +
    " · 산점도 표시 " +
    r.points.length +
    "쌍 · HOLD " +
    (r.excluded_pairs.HOLD || 0) +
    "건";
  if (r.summary.mean_bounds) {
    const [low, high] = r.summary.mean_bounds;
    $("statSummary").textContent +=
      " · 검출 한계 미만 포함 평균 범위 [" +
      statNumber(low) +
      ", " +
      statNumber(high) +
      ") " +
      r.units[r.y] +
      " · 표와 추세는 정량값만 집계";
  }
  const keys = [
      "n",
      "mean",
      "sd",
      "p05",
      "median",
      "p95",
      "below_limit",
      "missing",
    ],
    names = [
      "표본 수",
      "평균",
      "표본 표준편차",
      "5%",
      "중앙값",
      "95%",
      "검출 한계 미만",
      "결측",
    ];
  table(
    "statFacts",
    [
      Object.fromEntries(
        keys.map((k, i) => [names[i], statNumber(r.summary[k])]),
      ),
    ],
    names,
  );
  const trend = r.trend
    .filter((t) => t.n)
    .map((t) => ({ ...t, x: t[r.time], y: t.mean }));
  chart(
    "추세 · Wafer 평균",
    trend,
    r.time === "published_ms" ? "공개 시각 (ms)" : "측정 시각 (ms)",
    label(r.y),
    "trend",
  );
  chart(
    "분포 · Die 수",
    r.histogram.map((v) => ({ ...v, x: (v.lo + v.hi) / 2, y: v.count })),
    label(r.y),
    "빈도",
    "hist",
  );
  chart("산점도 · 동일 Die", r.points, label(r.x), label(r.y), "pairs");
}
function chart(title, points, xName, yName, kind) {
  const box = node("div", ""),
    canvas = node("canvas", "");
  box.append(node("h3", title));
  $("statGrid").append(box);
  if (!points.length) {
    box.append(node("p", "표시할 수치가 없습니다."));
    return;
  }
  canvas.width = 960;
  canvas.height = 640;
  canvas.setAttribute("aria-label", title + " · " + xName + " · " + yName);
  box.append(canvas);
  const ctx = canvas.getContext("2d");
  ctx.scale(2, 2);
  const hist = kind === "hist",
    line = kind === "trend";
  const x = points.map((p) => p.x),
    y = points.map((p) => p.y);
  const xmin = hist ? points[0].lo : Math.min(...x),
    xmax = hist ? points.at(-1).hi : Math.max(...x),
    ymin = hist ? 0 : Math.min(...y),
    ymax = Math.max(...y);
  const px = (v) =>
    xmin === xmax ? 260 : 80 + (366 * (v - xmin)) / (xmax - xmin);
  const py = (v) =>
    ymin === ymax ? 145 : 254 - (212 * (v - ymin)) / (ymax - ymin);
  ctx.font = "14px system-ui";
  ctx.fillStyle = "#394f62";
  ctx.fillText(yName, 12, 19);
  ctx.textAlign = "right";
  for (let i = 0; i <= 4; i++) {
    const v = ymin + ((ymax - ymin) * i) / 4;
    if (i && ymin === ymax) break;
    ctx.fillText(statNumber(v), 74, py(v) + 4);
    ctx.fillStyle = "#d2e0e5";
    ctx.fillRect(80, py(v), 366, 1);
    ctx.fillStyle = "#394f62";
  }
  ctx.textAlign = "center";
  ctx.fillText(xName, 260, 305);
  for (const v of new Set([xmin, xmax]))
    ctx.fillText(String(+v.toPrecision(7)), px(v), 277);
  ctx.strokeStyle = "#11766b";
  ctx.lineWidth = 2;
  if (line) {
    ctx.beginPath();
    points.forEach((p) => ctx.lineTo(px(p.x), py(p.y)));
    ctx.stroke();
  }
  for (const p of points) {
    ctx.fillStyle = hist ? "#318791" : line ? "#0b7065" : "#1564a48c";
    if (hist)
      ctx.fillRect(
        px(p.lo) + 1,
        py(p.y),
        px(p.hi) - px(p.lo) - 2,
        254 - py(p.y),
      );
    else {
      ctx.beginPath();
      ctx.arc(px(p.x), py(p.y), line ? 4 : 2.5, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  box.append(
    node(
      "small",
      hist ? "막대를 선택해 구간 확인" : "점을 선택해 원시 관측 확인",
    ),
  );
  canvas.onclick = (event) => {
    const pos = canvas.getBoundingClientRect(),
      left = ((event.clientX - pos.left) * 480) / pos.width,
      top = ((event.clientY - pos.top) * 320) / pos.height;
    const distance = (p) =>
      Math.hypot(px(p.x) - left, hist ? 0 : py(p.y) - top);
    const p = points.reduce((a, b) => (distance(a) < distance(b) ? a : b));
    $("statRaw").hidden = hist;
    if (hist) {
      $("statPoint").textContent =
        statNumber(p.lo) + " ~ " + statNumber(p.hi) + " · " + p.count + "개";
      return;
    }
    $("statPoint").textContent =
      p.sample +
      " · " +
      (line ? "Wafer 평균" : "Die (" + p.die_x + ", " + p.die_y + ")") +
      " · " +
      xName +
      " " +
      statNumber(p.x) +
      " · " +
      yName +
      " " +
      statNumber(p.y);
    $("statRaw").onclick = async () => {
      if (activeReport.context !== filter())
        throw Error("조회 조건 변경 후 통계를 다시 계산하세요.");
      $("sample").value = p.sample;
      $("binFilter").value = "";
      selected = p.index ?? 0;
      await loadSample();
      if (records.length && $("sample").value === p.sample) {
        if (line) $("plots").scrollIntoView({ block: "center" });
        else $("traceDie").click();
      }
    };
  };
}
