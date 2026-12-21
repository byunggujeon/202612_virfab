"use strict";

// Only local, unsent recipe edits are undoable. Issued work follows the ECO revision flow.
const draftsByLot = new Map();
let editSession,
  markedUids = new Set();
function clearMatrix() {
  draftsByLot.clear();
  editSession = null;
  markedUids.clear();
  $("matrixGrid").replaceChildren();
  $("matrixEditor").hidden = true;
  $("singleEditor").hidden = false;
  $("matrixMode").setAttribute("aria-pressed", "false");
  $("singleMode").setAttribute("aria-pressed", "true");
}
function switchDraft(context, fresh) {
  const form = $("trialForm");
  if (trialKey && editSession) {
    editSession.fields = Object.fromEntries(new FormData(form));
    draftsByLot.set(trialKey, editSession);
  }
  trialKey = context;
  editSession = draftsByLot.get(context) || {
    history: ["[]"],
    index: 0,
    columns: new Set(),
    fields: {},
    fresh,
  };
  form.reset();
  for (const name of ["name", "title", "objective"])
    form.elements.namedItem(name).value = editSession.fields[name] || "";
  readDraftRows();
  markedUids.clear();
  $("matrixFind").value = "";
  $("matrixNote").textContent = "";
  $("matrixGrid").replaceChildren();
  $("matrixFrom").replaceChildren();
  $("matrixColumn").replaceChildren();
  $("matrixStep").replaceChildren();
  $("matrixRecipe").replaceChildren();
  $("matrixRecipe").dataset.step = "";
}
function dropSubmittedDraft(key, fresh) {
  draftsByLot.delete(key);
  if (fresh)
    for (const [k, v] of draftsByLot) if (v.fresh) draftsByLot.delete(k);
  if (key !== trialKey) return;
  if (!trialCurrent.l) $("trialNewId").value = $("trialFoup").value = "";
}
function readDraftRows() {
  trialDraft.clear();
  for (const row of JSON.parse(editSession.history[editSession.index])) {
    if (!trialDraft.has(row.step)) trialDraft.set(row.step, new Map());
    const group = trialDraft.get(row.step);
    for (const uid of row.target) group.set(uid, row.recipe);
  }
}
function recordDraft(rows) {
  const text = JSON.stringify(rows);
  const { history, index } = editSession;
  if (history[index] !== text) {
    history.splice(index + 1);
    history.push(text);
    if (history.length > 31) history.shift();
    editSession.index = history.length - 1;
  }
  $("undoDraft").disabled = editSession.index === 0;
  $("redoDraft").disabled = editSession.index >= history.length - 1;
  $("clearDraft").disabled = !rows.length;
}
function moveDraft(offset) {
  const dest = editSession.index + offset;
  if (dest < 0 || dest >= editSession.history.length) return;
  editSession.index = dest;
  readDraftRows();
  renderTrialWafers();
}
$("clearDraft").onclick = () => {
  trialDraft.clear();
  renderTrialWafers();
};
$("undoDraft").onclick = () => moveDraft(-1);
$("redoDraft").onclick = () => moveDraft(1);

function trialOptions(step) {
  const existing = new Map();
  for (const id of trialCurrent.l?.trial_ids || []) {
    const e = state.experiments[id];
    if (!trialLive.includes(e.status) && e.status !== "ISSUED") continue;
    for (const row of e.rows)
      if (row.step === step)
        for (const uid of row.target) existing.set(uid, row.recipe);
  }
  const variants = values(master.variants).filter(
    (v) => v.step === step && (!trialCurrent.prior || v.id === "M15.SELECT@1"),
  );
  const menu = [
    [master.steps[step].recipe, "기본 POR · " + master.steps[step].recipe],
    ...variants.map((v) => [v.id, conditionName(v, true)]),
  ];
  return { existing, variants, menu };
}
function validateTrialRows(rows) {
  const known = new Map();
  for (const r of rows) {
    if (!trialCurrent.steps.includes(r.step))
      return (
        r.step + " 공정은 더 이상 신청할 수 없습니다. 아래 목록에서 제외하세요."
      );
    if (!known.has(r.step)) known.set(r.step, trialOptions(r.step).existing);
    const existing = known.get(r.step);
    const uid = r.target.find(
      (u) => existing.has(u) && existing.get(u) !== r.recipe,
    );
    if (uid)
      return (
        uid +
        " · " +
        r.step +
        " 기존 Recipe와 충돌합니다. 조건을 다시 선택하세요."
      );
  }
  return "";
}
function setMatrixMode(active) {
  $("singleEditor").hidden = active;
  $("matrixEditor").hidden = !active;
  $("matrixMode").setAttribute("aria-pressed", String(active));
  $("singleMode").setAttribute("aria-pressed", String(!active));
  if (active) renderMatrix();
}
$("singleMode").onclick = () => setMatrixMode(false);
$("matrixMode").onclick = () => setMatrixMode(true);

function stepChoices(keys) {
  return keys.map((k) => [k, k + " · " + master.steps[k].action_ko]);
}
function findMatrixSteps() {
  const search = $("matrixFind").value.trim().toLowerCase();
  const matches = stepChoices(trialCurrent.steps).filter(
    ([k, name]) =>
      !editSession.columns.has(k) && name.toLowerCase().includes(search),
  );
  choices("matrixStep", matches);
  $("matrixAdd").disabled = !matches.length;
  if (!matches.length) $("matrixStep").add(new Option("추가할 공정 없음", ""));
}
$("matrixFind").oninput = findMatrixSteps;
$("matrixFind").onkeydown = (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    $("matrixAdd").click();
  }
};
$("matrixAdd").onclick = () => {
  const k = $("matrixStep").value;
  if (!k) return;
  editSession.columns.add(k);
  $("matrixFind").value = "";
  renderMatrix(k);
  $("matrixGrid")
    .querySelector('[data-col="' + CSS.escape(k) + '"]')
    ?.scrollIntoView({ block: "nearest", inline: "nearest" });
};
$("matrixTrim").onclick = () => {
  for (const k of editSession.columns)
    if (!trialDraft.get(k)?.size) editSession.columns.delete(k);
  renderMatrix();
};
function chooseMatrixColumn() {
  const k = $("matrixColumn").value;
  if (!k) return;
  if ($("matrixRecipe").dataset.step !== k) {
    $("matrixRecipe").replaceChildren();
    $("matrixRecipe").dataset.step = k;
    choices("matrixRecipe", [...trialOptions(k).menu, ["", "미지정으로 변경"]]);
    $("matrixRecipe").selectedIndex = 0;
  }
  for (const head of $("matrixGrid").querySelectorAll("[data-col]"))
    head.setAttribute("aria-pressed", String(head.dataset.col === k));
}
$("matrixColumn").onchange = chooseMatrixColumn;
function updateMarks() {
  const n = markedUids.size;
  const all = $("matrixGrid").querySelector("thead input");
  if (all) {
    all.checked = n === trialCurrent.uids.length;
    all.indeterminate = n > 0 && !all.checked;
  }
  $("matrixFill").disabled = !n || !$("matrixColumn").value;
  $("matrixCopy").disabled = !n || !$("matrixColumn").value;
  $("matrixNote").textContent =
    n + "장 선택 · " + editSession.columns.size + "개 공정 표시";
}
function matrixBulk(edits) {
  if (!edits.length) {
    $("matrixNote").textContent = "복사할 조건이 없습니다.";
    return;
  }
  // Validate the complete rectangle before modifying the shared draft.
  for (const [k, v] of edits) {
    const { existing } = trialOptions(k);
    for (const uid of markedUids) {
      if (v && existing.has(uid) && existing.get(uid) !== v) {
        $("matrixNote").textContent =
          uid + " · " + k + " 기존 신청과 충돌해 모두 취소했습니다.";
        return;
      }
    }
  }
  for (const [k, v] of edits) {
    if (!trialDraft.has(k)) trialDraft.set(k, new Map());
    const group = trialDraft.get(k);
    for (const uid of markedUids)
      if (v) group.set(uid, v);
      else group.delete(uid);
  }
  renderTrialWafers();
  $("matrixNote").textContent =
    markedUids.size + "장에 " + edits.length + "개 열을 반영했습니다.";
}
$("matrixFill").onclick = () =>
  matrixBulk([[$("matrixColumn").value, $("matrixRecipe").value]]);
$("matrixCopy").onclick = () => {
  const uid = $("matrixFrom").value;
  matrixBulk(
    [...editSession.columns]
      .map((k) => [k, trialDraft.get(k)?.get(uid)])
      .filter(([, v]) => v),
  );
};
function matrixCell(row, uid, k, { menu, existing }) {
  const cell = row.insertCell(),
    prior = existing.get(uid);
  const key = trialDraft.get(k)?.get(uid) || "";
  const short = (value) =>
    master.variants[value]
      ? conditionName(master.variants[value]).split(" · ")[0]
      : "기본 POR";
  const select = optionsFor(
    [
      ["", prior ? "기존 · " + short(prior) : "미지정"],
      ...menu.map(([id]) => [id, short(id)]),
    ],
    key,
  );
  for (const option of select.options)
    if (option.value)
      option.title = menu.find((item) => item[0] === option.value)[1];
  select.dataset.step = k;
  select.dataset.uid = uid;
  select.setAttribute("aria-label", uid + " " + k + " Recipe");
  for (const opt of select.options)
    if (prior && opt.value && prior !== opt.value) opt.disabled = true;
  cell.dataset.kind =
    key && prior && key !== prior
      ? "conflict"
      : key
        ? key === menu[0][0]
          ? "por"
          : "edited"
        : prior
          ? "prior"
          : "empty";
  select.title = select.selectedOptions[0]?.title || prior || "미지정";
  select.onchange = () => {
    if (!trialDraft.has(k)) trialDraft.set(k, new Map());
    if (select.value) trialDraft.get(k).set(uid, select.value);
    else trialDraft.get(k).delete(uid);
    renderTrialWafers();
  };
  cell.append(select);
}
function renderMatrix(preferred) {
  const { uids, steps, l } = trialCurrent;
  const { columns } = editSession;
  for (const k of columns) if (!steps.includes(k)) columns.delete(k);
  for (const [k, rows] of trialDraft)
    if (rows.size && steps.includes(k)) columns.add(k);
  if (!columns.size) {
    const priorSteps = trialList(l || {})
      .filter((e) => trialLive.includes(e.status) || e.status === "ISSUED")
      .flatMap((e) => e.rows.map((r) => r.step));
    const initial = priorSteps.filter((k) => steps.includes(k));
    if (initial.length) for (const k of initial) columns.add(k);
    else
      for (const k of ["M16.01", "M17.05", "M21.01"])
        if (steps.includes(k)) columns.add(k);
    if (!columns.size) columns.add($("trialStep").value);
  }
  findMatrixSteps();
  const keys = [...columns];
  $("matrixTrim").disabled =
    !keys.some((k) => trialDraft.get(k)?.size) ||
    keys.every((k) => trialDraft.get(k)?.size);
  choices("matrixColumn", stepChoices(keys));
  if (preferred) $("matrixColumn").value = preferred;
  choices(
    "matrixFrom",
    uids.map((uid) => [uid]),
  );
  const host = $("matrixGrid"),
    top = host.scrollTop,
    left = host.scrollLeft;
  const active = document.activeElement;
  const grid = node("table", ""),
    th = grid.createTHead().insertRow(),
    body = grid.createTBody();
  const all = node("input", "");
  all.type = "checkbox";
  all.setAttribute("aria-label", "Wafer 전체 선택");
  const first = node("th", "");
  first.append(all, document.createTextNode(" Slot · UID"));
  th.append(first);
  const config = new Map();
  for (const k of keys) {
    config.set(k, trialOptions(k));
    const heading = node("th", "");
    const btn = draftButton(k + " · " + master.steps[k].action_ko, () => {
      $("matrixColumn").value = k;
      chooseMatrixColumn();
    });
    btn.dataset.col = k;
    heading.append(btn);
    th.append(heading);
  }
  let refocus;
  uids.forEach((uid, i) => {
    const row = body.insertRow(),
      td = row.insertCell(),
      box = node("input", "");
    box.type = "checkbox";
    box.checked = markedUids.has(uid);
    box.setAttribute("aria-label", uid + " 선택");
    const label = node("label", "");
    label.append(
      box,
      document.createTextNode(" " + (l?.slot_map[uid] ?? i + 1) + " · " + uid),
    );
    td.append(label);
    box.onchange = () => {
      if (box.checked) markedUids.add(uid);
      else markedUids.delete(uid);
      updateMarks();
    };
    for (const k of keys) {
      matrixCell(row, uid, k, config.get(k));
      if (active?.dataset.step === k && active.dataset.uid === uid)
        refocus = row.lastChild.firstChild;
    }
  });
  all.onchange = () => {
    markedUids = new Set(all.checked ? uids : []);
    for (const input of body.querySelectorAll("input"))
      input.checked = all.checked;
    updateMarks();
  };
  host.replaceChildren(grid);
  host.scrollLeft = left;
  host.scrollTop = top;
  refocus?.focus({ preventScroll: true });
  chooseMatrixColumn();
  updateMarks();
}
