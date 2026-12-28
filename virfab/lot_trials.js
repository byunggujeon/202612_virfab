"use strict";
const trialLive = ["SUBMITTED", "RESERVED", "ALLOCATED", "APPROVED"];
const trialStage = {
  SUBMITTED: "신청",
  RESERVED: "예약",
  ALLOCATED: "ENGR 승인 대기",
  APPROVED: "ECO 발행 대기",
  ISSUED: "발행",
  RETURNED: "반려",
  CANCELLED: "철회",
  EXPIRED: "예약 만료",
};
const trialWaiting = (lot) =>
  lot.trial_ids?.some(
    (id) =>
      trialLive.includes(state.experiments[id].status) ||
      state.experiments[id].change,
  );
let trialKey = "",
  trialDraft = new Map(),
  trialCurrent = null;
function resetTrialPanel() {
  trialKey = "";
  trialCurrent = null;
  $("trialChange").dataset.key = "";
  trialDraft.clear();
  for (const id of [
    "trialLot",
    "trialProfile",
    "trialSelect",
    "trialStep",
    "trialWafers",
    "trialMatrix",
    "trialPlan",
    "trialActions",
    "trialReviewRows",
    "trialDraft",
    "mesTrials",
  ])
    $(id).replaceChildren();
  $("trialNewId").value = $("trialFoup").value = "";
  $("trialMode").value = "existing";
  $("trialQty").value = 4;
}
function trialTable(id, lot, one = null) {
  const records = [];
  for (const name of lot?.trial_ids || []) {
    const e = state.experiments[name];
    if (one && name !== one.id) continue;
    for (const [i, r] of e.rows.entries()) {
      const jobs = lot.jobs
        .map((k) => state.jobs[k])
        .filter((j) => j.step === r.step);
      const done = r.target.filter((u) =>
        jobs.some((j) => j.completed[u] != null),
      ).length;
      records.push({
        실험: name,
        단계: trialStage[e.status],
        공정: r.step,
        Recipe: master.variants[r.recipe]
          ? conditionName(master.variants[r.recipe])
          : r.recipe,
        대상: r.target.join(", "),
        완료: e.status === "ISSUED" ? done + " / " + r.target.length : "—",
        EPS: e.rights?.[i],
      });
    }
  }
  table(id, records, ["실험", "단계", "공정", "Recipe", "대상", "완료", "EPS"]);
}
function renderMesTrials(l) {
  $("openTrials").disabled = !l;
  $("mesTrials").hidden = !l?.trial_ids?.length;
  if (!l) return;
  $("openTrials").onclick = () => {
    $("trialMode").value = "existing";
    choices("trialLot", [[l.id]]);
    $("trialPanel").open = true;
    page(2);
    $("trialPanel").scrollIntoView({ block: "start" });
  };
  if (!l.trial_ids) return;
  trialTable("mesTrials", l);
  if (trialWaiting(l))
    $("mesTrials").prepend(
      node(
        "p",
        "승인·발행 대기 중인 신청이 있습니다. 이 Lot의 실험 신청·조회에서 처리하세요.",
      ),
    );
}
function trialMatrix(l) {
  const steps = (l.trial_route || l.steps).filter((k) =>
    l.trial_ids.some((id) =>
      state.experiments[id].rows.some((r) => r.step === k),
    ),
  );
  const rows = l.uids.map((uid) => {
    const row = { Slot: l.slot_map[uid], UID: uid };
    for (const step of steps) {
      const job = l.jobs
        .map((k) => state.jobs[k])
        .find(
          (j) =>
            j.step === step && (!j.batch_uids || j.batch_uids.includes(uid)),
        );
      const rights = job?.lot_eps?.[uid] || [];
      const recipe =
        job?.recipe === master.steps[step].recipe
          ? "POR"
          : job?.recipe || "POR";
      row[step] = [
        recipe,
        ...rights.map((k) => state.eps[k].issue),
        job?.completed[uid] != null ? "✓" : "",
      ]
        .filter(Boolean)
        .join(" · ");
    }
    return row;
  });
  table("trialMatrix", rows, ["Slot", "UID", ...steps]);
}
function goTrialLot() {
  const key = $("trialLot").value;
  page(1);
  $("lot").value = key;
  mes();
  $("lotDetail").scrollIntoView({ block: "center" });
}
$("trialMes").onclick = goTrialLot;
function trialReview() {
  const l = state.lots[$("trialLot").value];
  const e = state.experiments[$("trialSelect").value];
  const box = $("trialActions");
  box.replaceChildren();
  if (!e || !l || !e.lot_scope || e.lots[0] !== l.id) return;
  renderAmendment(l, e);
  $("trialPhase").textContent = trialStage[e.status];
  $("trialSummary").textContent = [
    e.title,
    e.objective,
    "ENGR " + e.pi,
    "개정 " + e.plan_rev,
    e.status === "RESERVED" ? "만료 " + e.expires + " ms" : "",
    e.feedback,
  ]
    .filter(Boolean)
    .join(" · ");
  trialTable("trialReviewRows", l, e);
  trialMatrix(l);
  trialTable("trialPlan", l);
  const owner = e.pi === user.actor;
  function button(label, op, fn, enabled = true) {
    const b = node("button", label);
    b.disabled = !enabled || !can(op) || state.status === "CLOSED";
    if (!can(op)) b.title = op + " 권한 필요";
    b.onclick = fn;
    box.append(b);
    return b;
  }
  if (["SUBMITTED", "RESERVED", "EXPIRED"].includes(e.status))
    button("자동 배정", "AUTO_ALLOCATE", () => change("AUTO_ALLOCATE", e));
  if (e.status === "ALLOCATED")
    button(
      "ENGR 승인",
      "APPROVE",
      () => change("APPROVE", e, { content_hash: e.hash, decision: "APPROVE" }),
      owner,
    );
  if (e.status === "APPROVED")
    button("EPS 발행", "ISSUE", () => {
      if (confirm(l.id + " · " + e.id + " 실험 조건을 발행하시겠습니까?"))
        return change("ISSUE", e, {
          approval_ids: [e.hash],
          expected_revs: e.lot_revs,
        });
    });
  if (e.status === "ISSUED") {
    const view = node("button", "실험 결과 보기");
    view.onclick = () => {
      resetStudy();
      if (e.rows.length) $("studyStep").value = e.rows[0].step;
      choices("resultExp", [[e.id]]);
      $("filterLot").value = l.id;
      $("filterUid").value = $("asof").value = "";
      page(3);
    };
    box.append(view);
  }
  if (trialLive.includes(e.status)) {
    button(
      "신청 반려",
      "RETURN",
      () => {
        const feedback = prompt("반려 사유");
        if (feedback?.trim()) return change("RETURN", e, { feedback });
      },
      can("RETURN"),
    );
  }
  if ([...trialLive, "EXPIRED", "RETURNED"].includes(e.status))
    button(
      "신청 철회",
      "CANCEL",
      () => {
        if (confirm(e.id + " 신청을 철회할까요?"))
          return change("CANCEL", e, { scope: "ALL" });
      },
      owner,
    );
  if (e.status === "RETURNED" && owner)
    button("수정 후 재신청", "APPLY_LOT", () => {
      if ($("trialForm").hidden) throw Error($("trialContext").textContent);
      usePattern(copyApplication(e));
    });
  box.firstElementChild?.classList.add("accent");
}
$("trialSelect").onchange = trialReview;
function renderTrials() {
  const first = !$("trialProfile").options.length;
  if (first) {
    choices(
      "trialProfile",
      [...$("profile").options].map((o) => [o.value, o.text]),
    );
    $("trialProfile").value = "FULL";
    if (!values(state.lots).length) $("trialMode").value = "new";
  }
  const fresh = $("trialMode").value === "new";
  choices(
    "trialLot",
    values(state.lots).map((l) => [
      l.id,
      l.id +
        " · " +
        l.plan_rev +
        " · " +
        l.state +
        " · 신청 " +
        (l.trial_ids?.length || 0),
    ]),
  );
  $("trialExisting").hidden = $("trialMes").hidden = fresh;
  $("trialNew").hidden = !fresh;
  const l = fresh ? null : state.lots[$("trialLot").value];
  $("trialMes").disabled = !l;
  $("trialReview").hidden = !l?.trial_ids?.length;
  if (!$("trialReview").hidden) {
    choices(
      "trialSelect",
      l.trial_ids
        .slice()
        .reverse()
        .map((k) => [
          k,
          k +
            " · " +
            state.experiments[k].title +
            " · " +
            trialStage[state.experiments[k].status],
        ]),
    );
    trialReview();
  }
  const qty = +$("trialQty").value,
    profile = fresh ? $("trialProfile").value : l?.plan_rev;
  const route = fresh ? master.flows[profile] : l?.trial_route || l?.steps;
  let msg = "";
  if (!fresh && !l)
    msg = "기존 Lot이 없습니다. 신규 Lot과 함께 신청을 선택하세요.";
  else if (fresh && (!Number.isInteger(qty) || qty < 1 || qty > 25))
    msg = "Wafer 수를 1~25장으로 지정하세요.";
  else if (l?.state === "DONE" || l?.state === "PARTIAL_END")
    msg = "종료한 Lot입니다.";
  else if (l?.auto_split || l?.sort_stops?.length)
    msg = "재편 대기·자동 분할을 지정한 Lot은 재편 후 신청하세요.";
  else if (l?.jobs.some((k) => state.jobs[k].eps))
    msg =
      "공통 Plan으로 발행한 Lot입니다. 아래 실험의 EPS 변경 검토를 사용하세요.";
  else if (l && l.plan_rev !== "FULL" && !l.snapshot)
    msg = "MES에서 선행 상태를 계산한 뒤 신청하세요.";
  else if (!can("APPLY_LOT")) msg = "새 신청은 ENGR 권한이 필요합니다.";
  else if (state.status === "CLOSED") msg = "종료된 운전입니다.";
  $("trialPriorBox").hidden = !!state.rms || profile !== "M15";
  const prior = fresh
    ? profile === "M15" && $("trialPrior").value
    : l?.snapshot?.prior;
  const steps = (route || []).filter(
    (k, i) =>
      (!prior || k === "M15.05") &&
      !(k === "M23.01" && l?.transfer && l.lifecycle !== "RECEIVED") &&
      route.lastIndexOf(k) === i &&
      route.indexOf(k) === i &&
      (!l ||
        !l.jobs.length ||
        state.jobs[
          l.id +
            "/" +
            (["M21.01", "M20.02"].includes(k) && route.includes("M20.01")
              ? "M20.01"
              : k)
        ]?.state === "PLANNED"),
  );
  if (!msg && !steps.length) msg = "신청할 수 있는 미착수 공정이 없습니다.";
  $("trialContext").textContent =
    msg ||
    (l
      ? l.id +
        " · " +
        l.qty +
        "장 · " +
        l.state +
        " · " +
        (l.steps[l.cursor] || "완료") +
        " · " +
        (l.wait ? waits[l.wait] || l.wait : "")
      : "신규 Lot은 원래 Slot 번호 순서로 UID를 생성합니다.");
  $("trialForm").hidden = !!msg;
  if (msg) return;
  const uids = l
    ? l.uids
    : Array.from(
        { length: qty },
        (_, i) => "W" + String(i + 1).padStart(2, "0"),
      );
  const context = JSON.stringify([
    run,
    l?.id,
    l?.slot_rev,
    profile,
    prior,
    uids,
  ]);
  $("draftLocation").textContent =
    (l ? l.id : "신규 Lot") +
    " · " +
    uids.length +
    "장 · 조건과 실험 정보는 현재 계정과 운전에 자동 저장됩니다.";
  const changed = trialKey !== context;
  if (changed) {
    flushNote();
    switchDraft(context, fresh);
    $("trialStep").replaceChildren();
    const slots = uids.map((uid, i) => [String(l?.slot_map[uid] ?? i + 1)]);
    choices("slotStart", slots);
    choices("slotEnd", slots);
    $("slotStart").value = slots[0][0];
    $("slotEnd").value = slots.at(-1)[0];
  }
  const preferred = steps.filter((k) =>
    values(master.variants).some((v) => v.step === k),
  );
  const routeChanged =
    JSON.stringify(trialCurrent?.steps) !== JSON.stringify(steps);
  const step = $("trialStep").value;
  trialCurrent = { l, uids, steps, profile, prior };
  planTemplates();
  prepareDOE(changed);
  choices(
    "trialStep",
    [...preferred, ...steps.filter((k) => !preferred.includes(k))].map((k) => [
      k,
      k +
        " · " +
        master.steps[k].action_ko +
        (preferred.includes(k) ? "" : " · POR"),
    ]),
  );
  batchList(changed);
  if (
    changed ||
    routeChanged ||
    step !== $("trialStep").value ||
    $("trialWafers").dataset.rev !==
      JSON.stringify(l?.trial_ids?.map((k) => state.experiments[k].rev))
  )
    renderTrialWafers();
}
function renderTrialWafers() {
  const { l, uids } = trialCurrent,
    step = $("trialStep").value;
  if (!step) return;
  const { existing, variants, menu } = trialOptions(step);
  choices("trialRecipe", menu);
  const describe = () => {
    const selected = master.variants[$("trialRecipe").value];
    const factor = selected ? [selected] : variants;
    const base = [
      ...new Set(
        factor.map(
          (v) =>
            v.label + " " + v.nominal + (v.unit === "enum" ? "" : " " + v.unit),
        ),
      ),
    ].join(" / ");
    const note = {
      시간만:
        "장비 점유 시간만 변경됩니다. 물성·측정값 변화는 계산하지 않습니다.",
      "계측 위치":
        "기존 5개 위치를 유지하며 대칭 위치를 추가합니다. 점유 시간은 고정됩니다.",
      물성: "물성 계산에 적용합니다. 점유 시간은 고정됩니다.",
      "물성·시간": "물성 계산과 장비 점유 시간에 함께 적용합니다.",
    }[selected?.effect];
    $("trialImpact").textContent = variants.length
      ? "기본값 · " +
        base +
        "  " +
        (note || "실험 조건 " + variants.length + "개")
      : "물류·인계 단계로 기본 POR만 사용할 수 있습니다.";
  };
  $("trialRecipe").onchange = describe;
  describe();
  const host = $("trialWafers");
  host.replaceChildren();
  host.dataset.rev = JSON.stringify(
    l?.trial_ids?.map((k) => state.experiments[k].rev),
  );
  const group = trialDraft.get(step) || new Map();
  trialDraft.set(step, group);
  for (const uid of uids) {
    const label = node(
      "label",
      uid + (existing.has(uid) ? " · 기존 " + existing.get(uid) : ""),
    );
    const select = optionsFor([["", "미지정"], ...menu], group.get(uid) || "");
    select.dataset.uid = uid;
    for (const option of select.options)
      if (
        option.value &&
        existing.has(uid) &&
        option.value !== existing.get(uid)
      )
        option.disabled = true;
    select.onchange = () => {
      if (select.value) group.set(uid, select.value);
      else group.delete(uid);
      previewTrial();
    };
    label.append(select);
    host.append(label);
  }
  function applyRange(first, last) {
    if (first > last)
      throw Error("마지막 Slot을 시작 Slot 이상으로 지정하세요.");
    const selected = uids.filter((uid, i) => {
      const slot = l?.slot_map[uid] ?? i + 1;
      return first <= slot && slot <= last;
    });
    const conflict = selected.find(
      (u) => existing.has(u) && existing.get(u) !== $("trialRecipe").value,
    );
    if (conflict)
      throw Error(
        conflict + "의 기존 신청 조건과 다릅니다. 구간을 다시 선택하세요.",
      );
    for (const uid of selected) group.set(uid, $("trialRecipe").value);
    renderTrialWafers();
  }
  $("trialAll").onclick = () => applyRange(1, 25);
  $("trialRange").onclick = () =>
    applyRange(+$("slotStart").value, +$("slotEnd").value);
  $("trialClear").onclick = () => {
    group.clear();
    renderTrialWafers();
  };
  previewTrial();
}
function trialRows() {
  const rows = [];
  for (const [step, group] of trialDraft) {
    for (const recipe of new Set(group.values()))
      rows.push({
        step,
        recipe,
        target: trialCurrent.uids.filter((u) => group.get(u) === recipe),
      });
  }
  return rows;
}
function previewTrial() {
  const rows = trialRows();
  const error = validateTrialRows(rows);
  recordDraft(rows);
  saveSoon();
  showReview();
  if (!$("matrixEditor").hidden) renderMatrix();
  $("trialCount").classList.toggle("warning", !!error);
  $("trialCount").textContent =
    error ||
    rows.length +
      "개 조건 · " +
      new Set(rows.flatMap((r) => r.target)).size +
      "장 선택";
  $("submitTrial").disabled = !rows.length || !!error;
  table(
    "trialDraft",
    rows.map((r) => ({
      공정: r.step,
      Recipe: master.variants[r.recipe]
        ? conditionName(master.variants[r.recipe])
        : r.recipe,
      대상: r.target.join(", "),
      편집: "",
    })),
    ["공정", "Recipe", "대상", "편집"],
  );
  $("trialDraft")
    .querySelectorAll("tbody tr")
    .forEach((line, i) => {
      const r = rows[i],
        b = node("button", "제외");
      b.type = "button";
      b.onclick = () => {
        for (const uid of r.target) trialDraft.get(r.step).delete(uid);
        renderTrialWafers();
      };
      line.cells[3].append(b);
    });
}
$("trialStep").onchange = renderTrialWafers;
for (const id of [
  "trialMode",
  "trialLot",
  "trialProfile",
  "trialQty",
  "trialPrior",
])
  $(id).onchange = renderTrials;
$("trialForm").onsubmit = async (event) => {
  event.preventDefault();
  if ($("submitTrial").disabled || $("trialForm").hidden) return;
  const { l, profile } = trialCurrent;
  const lot = l?.id || $("trialNewId").value.trim(),
    carrier = $("trialFoup").value.trim();
  if (!lot || (!l && !carrier)) throw Error("Lot ID와 FOUP을 입력하세요.");
  const { name, title, objective } = formData(event),
    scope = run,
    submittedKey = trialKey;
  const rows = trialRows().map((r) => ({
    ...r,
    target: l ? r.target : r.target.map((uid) => lot + "-" + uid),
  }));
  const copies = batchRequests(name.trim());
  if (copies.length) {
    $("preflight").open = true;
    showReview();
    if ($("reviewSummary").classList.contains("warning"))
      throw Error("추가 Lot의 Slot을 확인하세요.");
    if (
      !confirm(
        "각 Lot에 별도 신청합니다.\n" +
          [name, ...copies.map((x) => x.id)].join("\n"),
      )
    )
      return;
  }
  const session = editSession,
    id = noteKey();
  if (session.sending) return;
  saveSoon();
  session.sending = true;
  $("trialForm").inert = true;
  try {
    await finishNoteWrites();
    if (session.failed) throw session.failed;
    if (scope !== run || submittedKey !== trialKey)
      throw Error("작성 대상이 변경되었습니다. 다시 확인하세요.");
    await send(
      "APPLY_LOT",
      { id: name.trim(), rev: 0 },
      {
        lot,
        slot_rev: l?.slot_rev || 0,
        title,
        objective,
        rows,
        copies,
        ...(session.rev ? { draft: { id, rev: session.rev } } : {}),
        ...(!l
          ? {
              create: {
                plan_rev: profile,
                qty: +$("trialQty").value,
                carrier,
                ...(profile === "M15" && $("trialPrior").value
                  ? { prior: $("trialPrior").value }
                  : {}),
              },
            }
          : {}),
      },
    );
  } finally {
    session.sending = false;
    $("trialForm").inert = false;
  }
  if (scope !== run) return;
  library.delete(id);
  dropSubmittedDraft(submittedKey, !l);
  if (submittedKey !== trialKey || tab !== 2) {
    if (submittedKey === trialKey) trialKey = "";
    await refresh();
    return;
  }
  trialKey = "";
  $("trialMode").value = "existing";
  choices("trialLot", [[lot]]);
  await refresh();
  $("trialSelect").value = name.trim();
  trialReview();
  $("trialReview").scrollIntoView({ block: "center" });
};
