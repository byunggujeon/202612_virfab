"use strict";

let routeSnapshot,
  selectedVisit = null,
  routeRequest = 0,
  waferRequest = 0,
  waferReport;
function resetTracking() {
  routeRequest++;
  waferRequest++;
  routeSnapshot = waferReport = null;
  selectedVisit = null;
  $("waferHistory").close();
  $("routeDetails").open = false;
}
function fabStamp(ms) {
  if (ms == null) return "—";
  return (
    Math.floor(ms / 86400000) +
    "일 " +
    new Date(ms % 86400000).toISOString().slice(11, 23)
  );
}
function spanText(ms) {
  if (ms == null) return "—";
  const seconds = Math.ceil(ms / 1000);
  return (
    (seconds >= 3600 ? Math.floor(seconds / 3600) + "시간 " : "") +
    (seconds >= 60 ? (Math.floor(seconds / 60) % 60) + "분 " : "") +
    (seconds % 60) +
    "초"
  );
}
function facts(id, items) {
  $(id).replaceChildren(
    ...items.map(([label, value]) => {
      const box = node("div", label);
      box.append(node("b", value));
      return box;
    }),
  );
}
async function loadJourney(lot) {
  const ticket = ++routeRequest,
    key = lot.id;
  if (routeSnapshot?.lot !== key) {
    selectedVisit = null;
    for (const id of ["routeStrip", "journeyFacts", "stepFocus", "routeRows"])
      $(id).replaceChildren();
    $("stepFocus").textContent = "공정 시간 계산 중…";
    routeSnapshot = null;
  }
  const data = await query("journey?lot=" + encodeURIComponent(key));
  if (ticket !== routeRequest || boardId !== key || tab !== 5) return;
  if (routeSnapshot?.steps.length !== data.steps.length) selectedVisit = null;
  routeSnapshot = data;
  const current = !data.done && data.steps[data.cursor];
  const next = data.steps.find(
    (r) =>
      !data.done &&
      r.state !== "CANCELLED" &&
      r.index >= data.cursor &&
      (r.experiments.length || r.pending.length),
  );
  const bottleneck = data.steps
    .filter((r) => r.cost > 0)
    .sort((a, b) => b.cost + b.wait - a.cost - a.wait)[0];
  const cause =
    lot.holds.map((id) => state.holds[id]?.code).join(", ") ||
    waits[lot.wait] ||
    lot.wait ||
    (lot.plan_rev !== "FULL" && !lot.snapshot && !lot.jobs.length
      ? "선행 상태 대기"
      : data.steps.some((r) => r.pending.length)
        ? "실험 발행 대기"
        : data.steps.some((r) => r.unavailable)
          ? "사용 가능 장비 없음"
          : "일정 미확정");
  facts("journeyFacts", [
    [
      data.done
        ? lot.lifecycle === "TRANSFERRED"
          ? "재편 완료"
          : "공정 종료"
        : lot.state === "CREATED"
          ? "지금 투입 시 예상"
          : "예상 완료",
      data.eta != null ? fabStamp(data.eta) : cause,
    ],
    ["잔여 가공 시간", (data.blocked ? "약 " : "") + spanText(data.remaining)],
    ["다음 실험 공정", next?.step || "—"],
    [
      "병목 후보",
      bottleneck
        ? bottleneck.step + " · " + spanText(bottleneck.cost + bottleneck.wait)
        : "—",
    ],
  ]);
  const strip = $("routeStrip");
  if (strip.children.length !== data.steps.length) {
    strip.replaceChildren(
      ...data.steps.map((r, i) =>
        draftButton(String(i + 1), () => {
          selectedVisit = i;
          drawFocus();
        }),
      ),
    );
  }
  for (const r of data.steps) {
    const b = strip.children[r.index];
    b.dataset.phase =
      r.state === "CANCELLED"
        ? "cancel"
        : r.index < data.cursor
          ? "done"
          : r === current
            ? "current"
            : r.pending.length
              ? "pending"
              : r.experiments.length
                ? "experiment"
                : "next";
    b.title = r.index + 1 + " · " + r.step + " " + r.action + " · " + r.state;
    b.setAttribute("aria-label", b.title);
  }
  drawFocus();
  if ($("routeDetails").open) drawRouteRows();
}
function drawFocus() {
  if (!routeSnapshot) return;
  const { cursor, steps } = routeSnapshot;
  const r =
    steps[selectedVisit ?? Math.min(cursor, steps.length - 1)] || steps.at(-1);
  if (!r) return;
  for (const b of $("routeStrip").children)
    b.setAttribute(
      "aria-pressed",
      String(b === $("routeStrip").children[r.index]),
    );
  $("stepFocus").textContent = [
    r.index + 1 + " / " + steps.length,
    r.step + " " + r.action,
    r.state,
    r.recipe,
    r.tool || (r.candidate ? "후보 " + r.candidate : ""),
    r.start == null ? "" : "시작 " + fabStamp(r.start),
    r.end != null
      ? "완료 " + fabStamp(r.end)
      : r.eta != null
        ? "예상 " + fabStamp(r.eta)
        : "",
    r.wait ? "장비 대기 " + spanText(r.wait) : "",
    r.experiments.join(", "),
    r.pending.length ? "발행 대기 " + r.pending.join(", ") : "",
  ]
    .filter(Boolean)
    .join(" · ");
}
$("focusStep").onclick = () => {
  selectedVisit = null;
  drawFocus();
};
function drawRouteRows() {
  if (!routeSnapshot) return;
  const rows = routeSnapshot.steps.map((r) => ({
    순번: r.index + 1,
    공정: r.step + " " + r.action,
    상태: r.state,
    "장비 / 후보": r.tool || (r.candidate ? "후보 " + r.candidate : "—"),
    Recipe: r.recipe,
    시작: fabStamp(r.start),
    "종료 / 예상":
      r.end != null
        ? fabStamp(r.end)
        : r.eta != null
          ? "예상 " + fabStamp(r.eta)
          : "—",
    "잔여 가공": spanText(r.cost),
    "장비 대기": spanText(r.wait),
    실험: [...r.experiments, ...r.pending].join(", "),
  }));
  table(
    "routeRows",
    rows,
    rows.length ? Object.keys(rows[0]) : [],
    routeSnapshot.lot,
  );
}
$("routeDetails").ontoggle = drawRouteRows;

function openWafer(lot, uid) {
  const pool = values(state.inventory.wafers).filter((w) =>
    w.path.includes(lot.id),
  );
  if (!pool.length) return problem(Error("해당 Lot의 Wafer가 없습니다."));
  choices(
    "waferId",
    pool.map((w) => [w.uid, w.uid + " · " + w.lot]),
  );
  $("waferId").value = uid || pool[0].uid;
  $("eventKind").value = $("eventFind").value = "";
  $("waferHistory").showModal();
  loadWafer();
}
$("waferOpen").onclick = () => openWafer(state.lots[boardId]);
$("mesWafer").onclick = () => openWafer(state.lots[$("lot").value]);
$("waferId").onchange = () => loadWafer();
$("waferClose").onclick = () => $("waferHistory").close();
$("waferHistory").onclose = () => {
  waferRequest++;
  waferReport = null;
};
async function loadWafer() {
  const uid = $("waferId").value,
    ticket = ++waferRequest;
  if (waferReport?.wafer.uid !== uid) {
    waferReport = null;
    $("waferFacts").replaceChildren();
    $("waferEvents").replaceChildren();
    $("waferMeta").textContent = "이력 확인 중…";
    $("eventCSV").disabled = true;
  }
  const report = await query("wafer?uid=" + encodeURIComponent(uid));
  if (ticket !== waferRequest || !$("waferHistory").open) return;
  waferReport = report;
  drawWaferEvents();
}
function eventGroup(r) {
  if (["계측", "전기검사"].includes(r.kind)) return "계측·검사";
  if (["보류", "처분"].includes(r.kind)) return "보류·처분";
  return r.job || r.kind === "재편" ? "공정" : "실험";
}
function yieldLabel(e) {
  if (!e?.bins || !Object.keys(e.bins).length) return "—";
  return (
    (e.ratio == null ? "미정" : (e.ratio * 100).toFixed(2) + "%") +
    " · PASS " +
    (e.bins.PASS || 0) +
    " / FAIL " +
    (e.bins.FAIL || 0) +
    " / HOLD " +
    (e.bins.HOLD || 0)
  );
}
function drawWaferEvents() {
  if (!waferReport) return;
  const { wafer: w, events } = waferReport;
  const find = $("eventFind").value.toLowerCase().trim(),
    kind = $("eventKind").value;
  const rows = events.filter(
    (r) =>
      (!kind || eventGroup(r) === kind) &&
      JSON.stringify(r).toLowerCase().includes(find),
  );
  const test = events.filter((r) => r.kind === "전기검사").at(-1);
  $("waferMeta").textContent =
    w.path.join(" → ") +
    " · " +
    w.location +
    " · " +
    w.lifecycle +
    " · " +
    rows.length +
    " / " +
    events.length +
    "건";
  facts("waferFacts", [
    ["완료 공정", events.filter((r) => r.job && r.end != null).length],
    [
      "보류 / 재작업",
      events.filter((r) => r.kind === "보류").length +
        " / " +
        events.filter((r) => r.kind === "재작업").length,
    ],
    ["최종 공개 수율", yieldLabel(test)],
  ]);
  const lines = rows.map((r) => ({
    "시작 / 발생": fabStamp(r.ms),
    유형: r.kind,
    Lot: r.lot,
    공정: [r.step, r.action].filter(Boolean).join(" "),
    "UID 완료 / 해제": fabStamp(r.end),
    장비: r.tool,
    Chamber: r.chambers?.join(", "),
    Recipe: r.recipe,
    "실험 / 담당": [...(r.experiment || []), r.actor]
      .filter(Boolean)
      .join(", "),
    상세: r.kind === "전기검사" ? yieldLabel(r) : r.detail || r.status,
    관측: r.sample ? "열기" : "",
    "공정 조건": r.params,
    EPS: r.eps?.join(", "),
    "Chamber 근거": r.source,
    "작업 종료": fabStamp(r.lot_end),
    작업: r.job,
  }));
  const fields = lines.length ? Object.keys(lines[0]) : [];
  table("waferEvents", lines, fields, w.uid + kind + find);
  $("waferEvents")
    .querySelectorAll("tbody tr")
    .forEach((tr, i) => {
      const r = rows[i];
      if (r.sample) {
        tr.cells[10].replaceChildren(
          draftButton(r.count + "건 보기", () => {
            $("waferHistory").close();
            boardResults(state.lots[r.lot], w.uid, { id: r.sample });
          }),
        );
      }
    });
  $("eventCSV").disabled = !rows.length;
  $("eventCSV").onclick = () => {
    const csv = [
      ["UID", ...fields],
      ...lines.map((line) => [w.uid, ...fields.map((field) => line[field])]),
    ]
      .map((row) =>
        row
          .map(
            (v) =>
              '"' +
              String(typeof v === "object" ? JSON.stringify(v) : (v ?? ""))
                .replace(/^[=+@-]/, "'$&")
                .replaceAll('"', '""') +
              '"',
          )
          .join(","),
      )
      .join("\r\n");
    const a = node("a", "");
    a.href = URL.createObjectURL(
      new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" }),
    );
    a.download = run + "-" + w.uid + "-history.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
}
$("eventFind").oninput = $("eventKind").onchange = drawWaferEvents;
