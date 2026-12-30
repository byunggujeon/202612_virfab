"use strict";

// The existing page indices are also used by trace and handoff shortcuts.
const menuIcons = [
  "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  "M3 21V9l6 4V9l6 4V3h4l2 18H3zM7 17h2m3 0h2",
  "M8 4h8M10 4v6L4 19q-1 2 2 2h12q3 0 2-2l-6-9V4M8 14h8",
  "M4 20V4m0 16h17M8 15v-4m5 4V6m5 9V9",
  "M4 7h10m4 0h2M4 17h2m4 0h10M14 4h4v6h-4zM6 14h4v6H6z",
  "M3 7l9-4 9 4-9 4zM3 12l9 4 9-4M3 17l9 4 9-4",
  "M4 5h4V3h8v2h4v16H4zM8 5v2h8V5M8 12l2 2 5-5M8 18h8",
  "M3 20V4M3 20H21M5 14L10 9L14 12L21 5M17 5H21V9",
  "M4 2h10l6 6v14H4zM14 2v6h6M8 12h8M10 10.5v3M8 17h8M14 15.5v3",
];
nav.forEach((btn, i) => {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const path = document.createElementNS(svg.namespaceURI, "path");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", menuIcons[i]);
  svg.append(path);
  btn.prepend(svg);
});

$("productionHost").append($("production"));
function reveal(id) {
  const el = $(id);
  if (el.tagName === "DETAILS") el.open = true;
  el.scrollIntoView({ block: "start" });
}
for (const b of document.querySelectorAll("[data-jump]"))
  b.onclick = () => reveal(b.dataset.jump);

let boardId = "";
const trialList = (lot) =>
  (lot.trial_ids || []).map((id) => state.experiments[id]);
const liveRequest = (e) => trialLive.includes(e.status) || !!e.change;
const terminalLot = (l) =>
  ["DONE", "PARTIAL_END"].includes(l.state) ||
  ["CLOSED", "MODULE_DONE", "SCRAPPED"].includes(l.lifecycle);
function resetWorkspaces() {
  boardId = "";
  $("boardFind").value = "";
  $("boardFilter").value = "all";
  $("queueActive").checked = false;
  $("equipmentFilter").replaceChildren();
  $("boardList").replaceChildren();
  $("boardExp").replaceChildren();
  $("boardOnly").checked = false;
  clearMatrix();
}
function lotLabel(l) {
  if (l.holds.length) return "보류";
  if (trialWaiting(l)) return "실험 대기";
  if (terminalLot(l)) return l.lifecycle === "CLOSED" ? "검사 완료" : "종료";
  return (
    {
      CREATED: "입고",
      RUNNING: "가공 중",
      MOVING: "반송 중",
      READY: "준비",
      RESERVED: "예약",
      WAIT_RESULT: "결과 대기",
      INTERRUPTED: "중단",
      STORED: "보관",
      SORTING: "재편 중",
    }[l.state] || l.state
  );
}
function lotBadge(l) {
  const el = node("span", lotLabel(l));
  el.className = "lotBadge";
  el.dataset.kind = l.holds.length
    ? "hold"
    : trialWaiting(l)
      ? "waiting"
      : terminalLot(l)
        ? "done"
        : "active";
  el.title = l.lifecycle + " · " + l.state;
  return el;
}
function progressMark(id, done, total) {
  const p = node("progress", "");
  p.max = total || 1;
  p.value = done;
  p.setAttribute("aria-label", id + " 완료한 공정 수");
  const box = node("div", "");
  box.className = "lotProgress";
  box.append(p, node("span", done + " / " + total));
  return box;
}
function openMesLot(l) {
  choices("lot", [[l.id]]);
  page(1);
  reveal("lot");
}
function openTrialEditor(l, exp = null, matrix = false) {
  $("trialMode").value = l ? "existing" : "new";
  if (l) choices("trialLot", [[l.id]]);
  if (exp) choices("trialSelect", [[exp.id]]);
  $("trialPanel").open = true;
  page(2);
  if (exp) {
    $("trialEdit").open = !!exp.change;
    reveal("trialReview");
  } else if (matrix && !$("trialForm").hidden) {
    setMatrixMode(true);
    reveal(l ? "trialForm" : "trialPanel");
  } else reveal("trialPanel");
}
function openBoard(id = "", filter = "all") {
  boardId = id;
  $("boardFilter").value = filter;
  $("boardFind").value = "";
  $("boardExp").replaceChildren();
  $("boardOnly").checked = false;
  page(5);
}
$("overviewMes").onclick = () => {
  page(1);
  reveal("lotForm");
};
$("mesBoard").onclick = () => openBoard($("lot").value);
$("overviewTrials").onclick = () => openBoard();
$("ecoBoard").onclick = () =>
  openBoard($("trialMode").value === "existing" ? $("trialLot").value : "");
$("queueAll").onclick = () => openBoard();
$("boardCreate").onclick = () => openTrialEditor(null, null, true);
$("queueActive").onchange = () => drawQueue(values(state.lots));

function drawQueue(lots) {
  dispatchOverview(lots);
  const include = lots.filter(
    (l) =>
      !$("queueActive").checked ||
      (!terminalLot(l) && l.lifecycle !== "CREATED"),
  );
  const score = (l) =>
    l.holds.length
      ? 0
      : trialWaiting(l)
        ? 1
        : terminalLot(l)
          ? 4
          : l.lifecycle === "CREATED"
            ? 3
            : 2;
  include.sort((a, b) => score(a) - score(b));
  const displayed = include.slice(0, 6);
  const rows = displayed.map((l) => ({
    Lot: l.id,
    Wafer: l.qty,
    상태: "",
    공정: l.steps[l.cursor] || "—",
    진행: "",
    위치: l.location,
    Port: l.port,
    대기: waits[l.wait] || l.wait || "—",
    보류: l.holds.join(", ") || "—",
    이동: "",
  }));
  table("queue", rows, rows.length ? Object.keys(rows[0]) : []);
  $("queueAll").textContent = "전체 보기 (" + lots.length + ")";
  if (!rows.length) {
    $("queue").textContent = lots.length
      ? "진행 중인 Lot이 없습니다."
      : "입고한 Lot이 없습니다. Lot 입고 또는 신규 Lot 실험으로 시작하세요.";
    return;
  }
  $("queue")
    .querySelectorAll("tbody tr")
    .forEach((tr, i) => {
      const l = displayed[i];
      tr.cells[0].replaceChildren(draftButton(l.id, () => openBoard(l.id)));
      tr.cells[2].append(lotBadge(l));
      tr.cells[4].append(progressMark(l.id, l.cursor, l.steps.length));
      tr.cells[9].append(draftButton("MES 열기", () => openMesLot(l)));
    });
}
function dashboard(lots, assets) {
  const model = [state.model, state.rms?.model || state.response].filter(Boolean).join(" + ");
  const legacy = state.model === "F08-UID@1" ? " · 이전 수율 모델" : "";
  $("runDescription").textContent = run + "  ·  " + model + legacy + "  ·  Seed " + state.seed +
    "  ·  Die Spec v" + state.die_spec;
  const pendingCount = lots.filter(trialWaiting).length;
  const held = lots.filter((l) => l.holds.length);
  const out = assets.filter((a) =>
    ["DOWN", "REVIEW", "QUALIFY"].includes(a.status),
  );
  const actionList = [
    [pendingCount, "실험 대기 Lot", () => openBoard("", "waiting")],
    [held.length, "보류 Lot", () => openBoard("", "hold")],
    [
      out.length,
      "장비 복구·재자격",
      () => {
        $("tool").value = out[0].id;
        page(4);
        reveal("tool");
      },
    ],
  ];
  $("pendingWork").replaceChildren();
  for (const [n, name, go] of actionList) {
    const b = draftButton(name, go);
    b.disabled = !n;
    b.append(node("b", n));
    $("pendingWork").append(b);
  }
  const counts = new Map();
  for (const a of assets) counts.set(a.status, (counts.get(a.status) || 0) + 1);
  choices("equipmentFilter", [
    ["", "전체"],
    ...[...counts].sort().map(([code, n]) => [code, code + " (" + n + ")"]),
  ]);
  filterEquipment();
  drawQueue(lots);
}
function filterEquipment() {
  const status = $("equipmentFilter").value;
  const btns = $("floor").querySelectorAll("button");
  for (const b of btns) b.hidden = !!status && b.dataset.state !== status;
  $("equipmentCount").textContent =
    [...btns].filter((b) => !b.hidden).length + " / " + btns.length + "대";
}
$("equipmentFilter").onchange = filterEquipment;

function showBoard() {
  const lots = values(state.lots);
  const queryText = $("boardFind").value.trim().toLowerCase(),
    filter = $("boardFilter").value;
  const matches = lots.filter((l) => {
    const exps = trialList(l);
    const relevant =
      filter === "all" ||
      (filter === "waiting" && exps.some(liveRequest)) ||
      (filter === "issued" && exps.some((e) => e.status === "ISSUED")) ||
      (filter === "hold" && l.holds.length) ||
      (filter === "done" && terminalLot(l)) ||
      (filter === "none" && !exps.length);
    return (
      relevant &&
      (!queryText ||
        [
          l.id,
          l.carrier,
          ...l.uids,
          ...exps.flatMap((e) => [e.id, e.title]),
        ].some((x) => x.toLowerCase().includes(queryText)))
    );
  });
  $("boardSummary").textContent =
    "전체 " +
    lots.length +
    " Lot  ·  검색 " +
    matches.length +
    " Lot  ·  신청·변경 대기 " +
    lots.filter(trialWaiting).length +
    " Lot";
  $("boardCreate").disabled = !can("APPLY_LOT") || state.status === "CLOSED";
  const list = $("boardList");
  const top = list.scrollTop;
  const previous = boardId;
  const lot = matches.find((l) => l.id === boardId) || matches[0];
  boardId = lot?.id || "";
  if (previous !== boardId) {
    $("boardExp").replaceChildren();
    $("boardOnly").checked = false;
  }
  list.replaceChildren();
  for (const l of matches) {
    const b = draftButton("", () => {
      boardId = l.id;
      $("boardOnly").checked = false;
      $("boardExp").replaceChildren();
      showBoard();
      if (matchMedia("(max-width: 980px)").matches) reveal("boardPane");
      else
        list
          .querySelector('[aria-pressed="true"]')
          ?.focus({ preventScroll: true });
    });
    b.setAttribute("aria-pressed", String(l === lot));
    b.dataset.lot = l.id;
    b.append(
      node("strong", l.id),
      lotBadge(l),
      node(
        "small",
        l.plan_rev +
          " · " +
          l.qty +
          "장 · 신청 " +
          (l.trial_ids?.length || 0) +
          "건",
      ),
    );
    list.append(b);
  }
  list.scrollTop = top;
  $("boardDetail").hidden = !lot;
  $("boardEmpty").hidden = !!lot;
  if (!lot) {
    $("boardEmpty").textContent = lots.length
      ? "검색 조건에 맞는 Lot이 없습니다."
      : "아직 입고된 Lot이 없습니다. 신규 Lot 실험으로 시작하세요.";
    return;
  }
  loadJourney(lot);
  const exps = trialList(lot);
  const blocked =
    lot.auto_split || lot.sort_stops?.length
      ? "재편 설정을 확인하세요."
      : lot.jobs.some((k) => state.jobs[k].eps)
        ? "공통 Plan의 실험은 ECO에서 검토하세요."
        : lot.plan_rev !== "FULL" && !lot.snapshot
          ? "MES에서 선행 상태를 계산하세요."
          : "";
  const enabled =
    can("APPLY_LOT") &&
    state.status !== "CLOSED" &&
    !terminalLot(lot) &&
    !blocked;
  $("boardName").replaceChildren(
    document.createTextNode(lot.id + " "),
    lotBadge(lot),
  );
  $("boardContext").textContent = [
    lot.carrier,
    lot.location,
    lot.plan_rev,
    lot.qty + "장",
    lot.steps[lot.cursor] || lot.lifecycle,
    dispatchSummary(lot),
  ].join("  ·  ");
  $("boardMes").onclick = () => openMesLot(lot);
  $("boardEdit").disabled = !enabled;
  $("boardEdit").onclick = () => openTrialEditor(lot, null, true);
  $("boardProgress").replaceChildren(
    progressMark(lot.id, lot.cursor, lot.steps.length),
  );
  $("boardMessage").textContent = [
    !terminalLot(lot) && blocked,
    ...(lot.holds || []),
    waits[lot.wait] || lot.wait,
  ]
    .filter(Boolean)
    .join(" · ");
  const pubs = state.publications.filter(
    (p) => p.lot === lot.id && p.published_ms <= state.ms,
  );
  const electrical = new Map(
    pubs.filter((p) => p.step === "M23.01").map((p) => [p.uid, p]),
  );
  const bins = [...electrical.values()].map((p) => p.bins);
  const pass = bins.reduce((sum, b) => sum + (b.PASS || 0), 0);
  const valid = pass + bins.reduce((sum, b) => sum + (b.FAIL || 0), 0);
  $("boardStats").replaceChildren();
  for (const [label, v] of [
    ["신청·변경 대기", exps.filter(liveRequest).length + "건"],
    ["발행", exps.filter((e) => e.status === "ISSUED").length + "건"],
    ["M23 공개", electrical.size + "장"],
    ["유효 Die 수율", valid ? ((100 * pass) / valid).toFixed(2) + "%" : "—"],
  ]) {
    const item = node("div", label);
    item.append(node("b", v));
    $("boardStats").append(item);
  }
  $("boardStudy").onclick = () => boardResults(lot);
  const next = {
    SUBMITTED: "자동 배정",
    RESERVED: "자동 배정",
    ALLOCATED: "ENGR 승인",
    APPROVED: "발행",
    REVIEW: "철회 검토",
    EXPIRED: "자동 배정",
  };
  const rows = exps.map((e) => ({
    실험: e.id,
    제목: e.title,
    ENGR: e.pi,
    상태: e.change ? "변경 검토" : trialStage[e.status],
    Wafer: new Set(e.rows.flatMap((r) => r.target)).size,
    공정: [...new Set(e.rows.map((r) => r.step))].join(", "),
    처리: "",
  }));
  table("boardRequests", rows, rows.length ? Object.keys(rows[0]) : []);
  if (!rows.length)
    $("boardRequests").textContent = "이 Lot의 개별 신청 이력이 없습니다.";
  $("boardRequests")
    .querySelectorAll("tbody tr")
    .forEach((tr, i) => {
      const e = exps[i];
      const action =
        e.change?.status === "SUBMITTED"
          ? "개정 자동 배정"
          : next[e.change?.status || e.status] || "상세";
      tr.cells[6].append(
        draftButton(action + " 열기", () => openTrialEditor(lot, e)),
      );
    });
  choices("boardExp", [
    ["", "전체"],
    ...exps
      .filter((e) => trialLive.includes(e.status) || e.status === "ISSUED")
      .map((e) => [e.id]),
  ]);
  drawWaferStatus(lot, electrical);
}
function boardResults(lot, uid = "", sample = null) {
  resetStudy();
  $("filterLot").value = lot.id;
  $("filterUid").value = uid;
  $("asof").value = "";
  choices("resultExp", [["", "전체"]]);
  $("sample").replaceChildren();
  if (sample) choices("sample", [[sample.id]]);
  $("binFilter").value = "";
  selected = 0;
  page(3);
}
function drawWaferStatus(lot, electrical) {
  const chosen = $("boardExp").value;
  const exps = trialList(lot).filter(
    (e) =>
      (!chosen || e.id === chosen) &&
      (trialLive.includes(e.status) || e.status === "ISSUED"),
  );
  const labels = new Map();
  const descriptions = new Map();
  const involved = new Set();
  const steps = new Set();
  for (const e of exps)
    for (const [i, r] of e.rows.entries()) {
      steps.add(r.step);
      for (const uid of r.target) {
        involved.add(uid);
        const key = uid + "/" + r.step;
        const j = state.jobs[lot.trial_jobs?.[e.rights?.[i]]?.[uid]];
        const done = j?.completed[uid] != null;
        const value =
          r.recipe === master.steps[r.step].recipe ? "POR" : r.recipe;
        if (!labels.has(key)) labels.set(key, []);
        const v = master.variants[r.recipe];
        if (v) descriptions.set(key, conditionName(v).split(" · ")[0]);
        labels
          .get(key)
          .push(
            (e.status === "ISSUED" ? (done ? "✓ " : "") : "대기 ") +
              value +
              " · " +
              e.id,
          );
      }
    }
  const cols = [...new Set(lot.trial_route || lot.steps)].filter((k) =>
    steps.has(k),
  );
  const wafers = lot.uids.filter(
    (uid) => !$("boardOnly").checked || involved.has(uid),
  );
  const jobs = lot.jobs.map((id) => state.jobs[id]);
  const fields = [
    "Slot",
    "UID",
    "공정 진행",
    "최근 완료",
    ...cols,
    "PASS",
    "FAIL",
    "HOLD",
    "수율 (%)",
  ];
  const lines = wafers.map((uid) => {
    const b = electrical.get(uid)?.bins;
    const n = b ? (b.PASS || 0) + (b.FAIL || 0) : 0;
    const applicable = jobs.filter(
      (j) => !j.batch_uids || j.batch_uids.includes(uid),
    );
    const completed = applicable.filter((j) => j.completed[uid] != null);
    const progress =
      completed.length + " / " + (applicable.length || lot.steps.length);
    return [
      lot.slot_map[uid],
      uid,
      progress,
      completed.at(-1)?.step || "—",
      ...cols.map((k) => labels.get(uid + "/" + k)?.join(" / ") || "—"),
      ...["PASS", "FAIL", "HOLD"].map((k) => (b ? b[k] || 0 : "—")),
      n ? ((100 * (b.PASS || 0)) / n).toFixed(2) : "—",
    ];
  });
  const host = $("boardWafers");
  const x = host.scrollLeft,
    y = host.scrollTop;
  const grid = node("table", "");
  const head = grid.createTHead().insertRow();
  for (const f of fields) head.append(node("th", f));
  const body = grid.createTBody();
  for (const line of lines) {
    const tr = body.insertRow();
    line.forEach((v, i) => {
      const td = tr.insertCell();
      if (i === 1)
        td.append(
          draftButton(v, () => boardResults(lot, v, electrical.get(v))),
          draftButton("이력", () => openWafer(lot, v)),
        );
      else if (i === 2) {
        const [done, total] = v.split(" / ").map(Number);
        td.append(progressMark(line[1], done, total));
      } else {
        td.textContent = v;
        const caption = descriptions.get(line[1] + "/" + fields[i]);
        if (caption) td.append(node("small", caption));
      }
    });
  }
  if (!lines.length) host.textContent = "표시할 Wafer가 없습니다.";
  else host.replaceChildren(grid);
  host.scrollLeft = x;
  host.scrollTop = y;
  $("boardCsv").disabled = !lines.length;
  $("boardCsv").onclick = () => {
    const quoted = (x) =>
      '"' +
      String(x)
        .replace(/^[=+@-]/, "'$&")
        .replaceAll('"', '""') +
      '"';
    const csv = [fields, ...lines]
      .map((line) => line.map(quoted).join(","))
      .join("\r\n");
    const a = node("a", "");
    a.download = run + "-" + lot.id + "-wafers.csv";
    a.href = URL.createObjectURL(
      new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" }),
    );
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  };
}
$("boardFind").oninput = showBoard;
for (const id of ["boardFilter", "boardExp", "boardOnly"])
  $(id).onchange = showBoard;
