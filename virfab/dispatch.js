"use strict";

const policyNames = {
  CONSTRAINT: "제약 우선 · Q 긴급 → HOT → 일반, 동순위는 납기순",
  FIFO: "FIFO · 먼저 준비된 Lot 순",
  EDD: "EDD · 납기가 빠른 순, 미지정은 마지막",
  SPT: "SPT · 다음 공정 예상 가공 시간이 짧은 순",
};
let dispatchSelection,
  dispatchFilter,
  priorityBase,
  priorityBusy = false;
const dueLate = (l) =>
  !terminalLot(l) && l.due_ms != null && l.due_ms < state.ms;
const qAlert = (l) =>
  ["URGENT", "EXPIRED"].includes(state.dispatch.windows[l.id]?.status);
const dispatchGroups = [
  ["전체", () => true],
  ["배정 후보", (l, ranks) => ranks.has(l.id)],
  ["HOT", (l) => l.priority === "HOT" && !terminalLot(l)],
  ["납기 초과", dueLate],
  ["Q 긴급·초과", qAlert],
  ["보류", (l) => l.holds.length > 0],
];
function qDuration(ms) {
  const abs = Math.abs(ms);
  return abs < 1000 ? abs + " ms" : spanText(Math.floor(abs / 1000) * 1000);
}
function qLabel(l) {
  const q = state.dispatch.windows[l.id];
  if (q)
    return (
      (q.status === "EXPIRED"
        ? "초과 "
        : q.status === "URGENT"
          ? "긴급 · 잔여 "
          : "잔여 ") + qDuration(q.remaining_ms)
    );
  if (l.wait === "Q_SPLIT_REQUIRED") return "분할 필요";
  if (l.forecast && l.loaded_ms == null && !terminalLot(l)) {
    const spare = state.dispatch.q_limit_ms - l.forecast.max_q_ms;
    return (spare < 0 ? "예상 초과 " : "예상 여유 ") + qDuration(spare);
  }
  return "";
}
function dispatchSummary(l) {
  return [
    l.priority === "HOT" ? "HOT" : "일반",
    l.due_ms != null
      ? (dueLate(l) ? "납기 초과 " : "납기 ") + fabStamp(l.due_ms)
      : "",
    qLabel(l) ? "Q " + qLabel(l) : "",
  ]
    .filter(Boolean)
    .join(" · ");
}
function dispatchOverview(lots) {
  const d = state.dispatch;
  const late = lots.filter(dueLate).length,
    urgent = lots.filter(qAlert).length;
  $("dispatchOverview").textContent = [
    policyNames[d.policy],
    "배정 후보 " + d.order.length + "건",
    "납기 초과 " + late + "건",
    "Q 긴급·초과 " + urgent + "건",
  ].join("   ·   ");
  $("dispatchOverview").classList.toggle("attention", !!(late || urgent));
}
function dispatchWait(l) {
  if (l.holds.length)
    return "보류 · " + l.holds.map((id) => state.holds[id].code).join(", ");
  if (l.state === "READY" && l.ready_ms > state.ms)
    return "준비 예정 " + fabStamp(l.ready_ms);
  if (l.lifecycle === "CREATED") return "투입 전";
  return waits[l.wait] || l.wait || lotLabel(l);
}
function openDispatch(key) {
  dispatchSelection = key || "";
  dispatchFilter = 0;
  priorityBase = null;
  $("dispatchFind").value = "";
  $("dispatchSort").value = "rank";
  $("dispatchPanel").showModal();
  drawDispatch();
  $("dispatchPanel").scrollTop = 0;
}
$("dispatchOpen").onclick = () => openDispatch();
$("mesDispatch").onclick = () => openDispatch($("lot").value);
$("boardDispatch").onclick = () => openDispatch(boardId);
$("dispatchClose").onclick = () => $("dispatchPanel").close();
$("dispatchRefresh").onclick = () => refresh();
$("dispatchFind").oninput = $("dispatchSort").onchange = drawDispatch;
function showPriority(l) {
  priorityBase = l;
  $("priorityLevel").value = l.priority;
  $("priorityDue").value = l.due_ms ?? "";
  $("priorityReason").value = "";
  $("priorityMessage").textContent = "";
  $("priorityHistory").open = false;
}
function drawDispatch() {
  const d = state.dispatch,
    lots = values(state.lots);
  const ranks = new Map(d.order.map((k, i) => [k, i + 1]));
  $("dispatchContext").textContent = [
    run,
    fabStamp(state.ms),
    policyNames[d.policy],
  ].join(" · ");
  $("dispatchFilters").replaceChildren(
    ...dispatchGroups.map(([label, test], i) => {
      const b = draftButton(label, () => {
        dispatchFilter = i;
        drawDispatch();
      });
      b.append(node("strong", lots.filter((l) => test(l, ranks)).length));
      b.setAttribute("aria-pressed", String(i === dispatchFilter));
      return b;
    }),
  );
  const find = $("dispatchFind").value.trim().toLowerCase();
  const sort = $("dispatchSort").value;
  const experimentNames = new Map();
  for (const e of values(state.experiments)) {
    for (const id of e.issued_lots || e.lots) {
      if (!experimentNames.has(id)) experimentNames.set(id, []);
      experimentNames.get(id).push(e.id, e.title);
    }
  }
  const selected = lots.filter(
    (l) =>
      dispatchGroups[dispatchFilter][1](l, ranks) &&
      (!find ||
        [
          l.id,
          l.carrier,
          l.product,
          l.plan_rev,
          ...l.uids,
          ...l.steps,
          ...(experimentNames.get(l.id) || []),
        ].some((v) => v?.toLowerCase().includes(find))),
  );
  const order = (l) =>
    sort === "due"
      ? l.due_ms
      : sort === "q"
        ? d.windows[l.id]?.remaining_ms
        : sort === "rank"
          ? ranks.get(l.id)
          : 0;
  selected.sort(
    (a, b) =>
      (order(a) ?? Infinity) - (order(b) ?? Infinity) ||
      a.id.localeCompare(b.id),
  );
  $("dispatchCount").textContent =
    selected.length + " / " + lots.length + " Lot";
  const rows = selected.map((l) => ({
    순서: ranks.get(l.id),
    Lot: l.id,
    우선순위: l.priority === "HOT" ? "HOT" : "일반",
    납기:
      l.due_ms == null
        ? "—"
        : (dueLate(l) ? "초과 · " : "") + fabStamp(l.due_ms),
    "Q 여유": qLabel(l) || "—",
    "현재 공정": terminalLot(l) ? "—" : l.steps[l.cursor],
    "상태·대기 사유": dispatchWait(l),
    ...(d.policy === "SPT"
      ? { "예상 가공": spanText(d.estimates_ms[l.id]) }
      : {}),
    "다음 공정": terminalLot(l) ? "—" : l.steps[l.cursor + 1],
    장수: l.qty,
    위치: l.location,
    FOUP: l.carrier,
    제품: l.product,
    Plan: l.plan_rev,
  }));
  table(
    "dispatchRows",
    rows,
    rows.length ? Object.keys(rows[0]) : [],
    JSON.stringify([dispatchFilter, find, sort]),
  );
  $("dispatchNote").textContent =
    "순서는 준비된 Lot의 배정 검토 순서입니다. 장비·Port, 실험 발행과 Q 제약에 따라 실제 시작 순서는 달라집니다. Lot ID를 눌러 상세 정보를 확인하세요.";
  if (!selected.some((l) => l.id === dispatchSelection)) {
    dispatchSelection = selected[0]?.id;
    priorityBase = null;
  }
  $("dispatchRows")
    .querySelectorAll("tbody tr")
    .forEach((tr, i) => {
      const l = selected[i];
      tr.classList.toggle("chosen", l.id === dispatchSelection);
      const b = draftButton(l.id, () => {
        dispatchSelection = l.id;
        drawDispatch();
        $("dispatchDetail").scrollIntoView({ block: "nearest" });
      });
      b.setAttribute("aria-pressed", String(l.id === dispatchSelection));
      tr.cells[1].replaceChildren(b);
      if (l.priority === "HOT") tr.cells[2].className = "hot";
      if (dueLate(l)) tr.cells[3].className = "attention";
      if (qAlert(l)) tr.cells[4].className = "attention";
    });
  const l = selected.find((lot) => lot.id === dispatchSelection);
  $("dispatchDetail").hidden = !l;
  if (!l) return;
  const editing =
    priorityBase &&
    ($("priorityLevel").value !== priorityBase.priority ||
      $("priorityDue").value !== String(priorityBase.due_ms ?? "") ||
      $("priorityReason").value);
  if (priorityBase?.id !== l.id || (!editing && priorityBase.rev !== l.rev))
    showPriority(l);
  const q = d.windows[l.id],
    block = state.flow.waits.find((w) => w.lot === l.id);
  $("priorityName").textContent = l.id + " · " + dispatchSummary(l);
  $("dispatchReason").textContent = [
    dispatchWait(l),
    l.state === "READY" ? "준비 시각 " + fabStamp(l.ready_ms) : "",
    block?.owners.length
      ? block.resources.join(", ") + " 점유 Lot " + block.owners.join(", ")
      : "",
    q ? "첫 마감 " + q.uid + " · " + fabStamp(q.limit_ms) : "",
    l.due_ms != null && !terminalLot(l)
      ? (dueLate(l) ? "납기 초과 " : "납기까지 ") +
        spanText(Math.abs(l.due_ms - state.ms))
      : "",
    priorityBase.rev !== l.rev
      ? "작성 중 Lot 상태가 변경됐습니다. 적용 시 최신 상태를 확인하세요."
      : "",
    l.lifecycle === "ACTIVE" && !l.sorting && !l.disposition
      ? ""
      : "투입 후 ACTIVE 상태에서 재편·처분 작업이 없을 때 변경할 수 있습니다.",
    !can("PRIORITY") ? "우선순위 변경에는 OP 권한이 필요합니다." : "",
  ]
    .filter(Boolean)
    .join(" · ");
  $("priorityForm").hidden =
    !can("PRIORITY") ||
    l.lifecycle !== "ACTIVE" ||
    !!l.sorting ||
    !!l.disposition ||
    state.status === "CLOSED";
  $("dispatchHold").disabled =
    priorityBusy ||
    !can("HOLD") ||
    terminalLot(l) ||
    !!l.sorting ||
    !!l.disposition ||
    state.status === "CLOSED";
  $("prioritySave").disabled = priorityBusy;
  dueHint();
  $("priorityHistory").hidden = !l.priority_history?.length;
  if (l.priority_history?.length) {
    const label = (x) =>
      (x.priority === "HOT" ? "HOT" : "일반") +
      " · " +
      (x.due_ms == null ? "납기 미지정" : fabStamp(x.due_ms));
    table(
      "priorityLog",
      l.priority_history
        .slice()
        .reverse()
        .map((h) => ({
          시각: fabStamp(h.ms),
          담당: h.actor,
          변경전: label(h.before),
          변경후: label(h.after),
          사유: h.reason,
        })),
      ["시각", "담당", "변경전", "변경후", "사유"],
      l.id,
    );
  }
}
function dueHint() {
  const value = $("priorityDue").value;
  $("priorityHint").textContent =
    (value === ""
      ? "납기 미지정"
      : $("priorityDue").validity.valid
        ? "납기 " +
          fabStamp(+value) +
          (+value < state.ms ? " · 현재 시각 경과" : "")
        : "0 이상의 정수 ms를 입력하세요.") +
    (state.dispatch.policy === "CONSTRAINT"
      ? " · 변경은 다음 배정부터 반영됩니다."
      : state.dispatch.policy === "EDD"
        ? " · 납기만 배정 순서에 반영됩니다."
        : " · 현재 정책에서는 HOT과 납기가 배정 순서에 영향을 주지 않습니다.");
}
$("priorityDue").oninput = dueHint;
for (const b of document.querySelectorAll("[data-due-hours]")) {
  b.onclick = () => {
    const hours = Number(b.dataset.dueHours);
    $("priorityDue").value = hours ? state.ms + hours * 3600000 : "";
    dueHint();
  };
}
$("dispatchMes").onclick = () => {
  $("dispatchPanel").close();
  openMesLot(state.lots[dispatchSelection]);
};
$("dispatchLot").onclick = () => {
  $("dispatchPanel").close();
  openBoard(dispatchSelection);
};
async function dispatchCommand(op, args, reason) {
  if (priorityBusy) return;
  const lot = priorityBase,
    scope = run;
  priorityBusy = true;
  $("prioritySave").disabled = $("dispatchHold").disabled = true;
  try {
    await send(op, lot, args, false, reason);
    if (run !== scope) return;
    await refresh();
    if (run === scope && dispatchSelection === lot.id && state.lots[lot.id]) {
      showPriority(state.lots[lot.id]);
      $("priorityMessage").textContent =
        lot.id + (op === "HOLD" ? " 보류 완료" : " 변경 완료");
      drawDispatch();
    }
  } catch (error) {
    if (run !== scope) return;
    if (error.code === "STALE") {
      await refresh();
      if (run === scope && dispatchSelection === lot.id && state.lots[lot.id]) {
        showPriority(state.lots[lot.id]);
        drawDispatch();
      }
    }
    if (run === scope && dispatchSelection === lot.id)
      $("priorityMessage").textContent = error.message;
  } finally {
    priorityBusy = false;
    if ($("dispatchPanel").open) drawDispatch();
  }
}
$("priorityForm").onsubmit = (event) => {
  event.preventDefault();
  const reason = $("priorityReason").value.trim();
  if (!reason) {
    $("priorityMessage").textContent = "변경 사유를 입력하세요.";
    return;
  }
  const args = {
    priority: $("priorityLevel").value,
    due_ms:
      $("priorityDue").value === "" ? null : Number($("priorityDue").value),
  };
  if (
    args.priority === priorityBase.priority &&
    args.due_ms === (priorityBase.due_ms ?? null)
  ) {
    $("priorityMessage").textContent = "변경된 우선순위 또는 납기가 없습니다.";
    return;
  }
  return dispatchCommand("PRIORITY", args, reason);
};
$("dispatchHold").onclick = () => {
  const code = prompt(dispatchSelection + " 보류 사유")?.trim();
  if (code)
    return dispatchCommand("HOLD", { scope: "LOT", reason_code: code }, code);
};
