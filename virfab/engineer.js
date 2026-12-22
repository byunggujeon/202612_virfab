"use strict";

// Version checks are per editor. Listing another tab's saves must not rebase local edits.
let library = new Map(),
  noteQueue = Promise.resolve(),
  noteTimer,
  deskFilter = "",
  notePending;
function resetDesk() {
  library.clear();
  deskFilter = "";
  $("deskFind").value = "";
  $("librarySelect").replaceChildren();
  $("batchTargets").replaceChildren();
  $("preflight").open = false;
}
async function loadNotes() {
  const scope = run;
  const reply = await query("notebook");
  if (scope === run)
    library = new Map(reply.items.map((item) => [item.id, item]));
}
function noteKey() {
  const { l, profile, prior, uids } = trialCurrent;
  return l
    ? "lot/" + l.id
    : "new/" + profile + "/" + uids.length + "/" + (prior || "");
}
function draftBody() {
  const { l, profile, prior, uids } = trialCurrent;
  const slots =
    l?.slot_map || Object.fromEntries(uids.map((u, i) => [u, i + 1]));
  const { name, title, objective } = Object.fromEntries(
    new FormData($("trialForm")),
  );
  return {
    lot: l?.id || "",
    newId: l ? "" : $("trialNewId").value,
    carrier: l ? "" : $("trialFoup").value,
    slotRev: l?.slot_rev || 0,
    slots,
    qty: uids.length,
    profile,
    prior: prior || "",
    label: "",
    name,
    title,
    objective,
    rows: trialRows().map((r) => ({
      step: r.step,
      recipe: r.recipe,
      slots: r.target.map((u) => slots[u]),
    })),
  };
}
function hasDraft(d) {
  return (
    d.rows.length || d.name || d.title || d.objective || d.newId || d.carrier
  );
}
function noteStatus(text, bad = false) {
  $("draftStatus").textContent = text;
  $("draftStatus").classList.toggle("warning", bad);
}
function writeNote(id, rev, body, scope = run) {
  return api("runs/" + encodeURIComponent(scope) + "/notebook", {
    id,
    rev,
    body,
  });
}
function flushNote() {
  clearTimeout(noteTimer);
  const todo = notePending;
  notePending = null;
  if (!todo) return noteQueue;
  const { id, scope, session, body } = todo;
  noteQueue = noteQueue
    .then(async () => {
      if (session.failed) return;
      const saved = await writeNote(id, session.rev, body, scope);
      session.rev = saved.rev;
      if (scope === run) library.set(id, saved);
      if (session === editSession && !notePending)
        noteStatus(
          "저장 완료 · " + new Date(saved.updated).toLocaleTimeString("ko-KR"),
        );
    })
    .catch((error) => {
      session.failed = error;
      if (session === editSession)
        noteStatus("저장 실패 · " + error.message, true);
      problem(error);
    });
  return noteQueue;
}
async function finishNoteWrites() {
  await flushNote();
}
function saveSoon(force = false) {
  if (
    !trialCurrent ||
    !editSession ||
    $("trialForm").hidden ||
    !trialKey ||
    editSession.sending ||
    !can("APPLY_LOT")
  )
    return;
  if (editSession.failed) return;
  const body = draftBody(),
    stamp = JSON.stringify(body);
  if (
    !force &&
    !editSession.rev &&
    !editSession.started &&
    !hasDraft({ ...body, newId: "", carrier: "" })
  )
    return;
  if (
    !force &&
    (stamp === editSession.stamp || (!editSession.stamp && !hasDraft(body)))
  )
    return;
  editSession.started = true;
  editSession.header = [body.newId, body.carrier];
  editSession.stamp = stamp;
  notePending = { scope: run, session: editSession, id: noteKey(), body };
  noteStatus("저장 중…");
  clearTimeout(noteTimer);
  if (force) flushNote();
  else noteTimer = setTimeout(flushNote, 320);
}
window.addEventListener("pagehide", flushNote);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) flushNote();
});
for (const el of [
  $("trialNewId"),
  $("trialFoup"),
  ...$("trialForm").querySelectorAll(
    "input[name=name],input[name=title],input[name=objective]",
  ),
]) {
  el.addEventListener("input", () => {
    saveSoon();
    showReview();
  });
}
$("storeDraft").onclick = () => {
  if (editSession.invalid) throw editSession.failed;
  editSession.failed = null;
  saveSoon(true);
};
function loadRows(d, copy) {
  const { l, uids, profile, prior } = trialCurrent;
  if (d.profile !== profile || (d.prior || "") !== (prior || ""))
    throw Error("경로와 선행 조건이 일치하는 Lot을 선택하세요.");
  if (
    !copy &&
    l &&
    (l.slot_rev !== d.slotRev || uids.some((u) => l.slot_map[u] !== d.slots[u]))
  )
    throw Error("Slot이 변경되어 저장본을 복구할 수 없습니다.");
  const rows = d.rows.map((r) => {
    const target = uids.filter((uid, i) =>
      r.slots.includes(l?.slot_map[uid] ?? i + 1),
    );
    if (target.length !== r.slots.length)
      throw Error(r.step + " 대상 Slot이 없는 Lot입니다.");
    if (
      !master.steps[r.step] ||
      !trialOptions(r.step).menu.some(([key]) => key === r.recipe)
    )
      throw Error(r.step + "에서 사용할 수 없는 조건입니다.");
    return { step: r.step, recipe: r.recipe, target };
  });
  if (copy) {
    const error = validateTrialRows(rows);
    if (error) throw Error(error);
    if (
      hasDraft({ ...draftBody(), newId: "", carrier: "" }) &&
      !confirm("작성 중인 조건과 실험 정보를 교체할까요?")
    )
      return false;
  }
  for (const k of ["name", "title", "objective"])
    $("trialForm").elements.namedItem(k).value =
      copy && k === "name" ? "" : d[k];
  if (!l && !copy) {
    $("trialNewId").value = d.newId;
    $("trialFoup").value = d.carrier;
    editSession.header = [d.newId, d.carrier];
  }
  if (!copy) {
    editSession.history = [JSON.stringify(rows)];
    editSession.index = 0;
  } else recordDraft(rows);
  readDraftRows();
  editSession.columns = new Set(rows.map((r) => r.step));
  if (rows.length && trialCurrent.steps.includes(rows[0].step))
    $("trialStep").value = rows[0].step;
  return true;
}
function attachNote() {
  const saved = library.get(noteKey());
  if (editSession.header && !trialCurrent.l)
    [$("trialNewId").value, $("trialFoup").value] = editSession.header;
  if (editSession.rev === undefined) {
    editSession.rev = saved?.rev || "";
    if (saved) {
      try {
        loadRows(saved.body, false);
      } catch (e) {
        editSession.failed = e;
        editSession.invalid = true;
      }
    }
  }
  editSession.stamp = JSON.stringify(draftBody());
  if (editSession.failed) noteStatus(editSession.failed.message, true);
  else noteStatus(editSession.rev ? "저장된 초안" : "자동 저장 사용");
  $("batchPanel").hidden = !trialCurrent.l;
  delete $("batchTargets").dataset.invalid;
  $("batchTargets").replaceChildren();
  $("preflight").open = false;
  $("patternLabel").value = "";
}
$("reloadDraft").onclick = async () => {
  const key = trialKey;
  await finishNoteWrites();
  await loadNotes();
  if (key !== trialKey) return;
  const saved = library.get(noteKey());
  if (!saved) return noteStatus("저장된 초안이 없습니다.", true);
  if (!confirm("현재 입력을 서버 저장본으로 교체할까요?")) return;
  loadRows(saved.body, false);
  editSession.rev = saved.rev;
  editSession.failed = null;
  editSession.invalid = false;
  editSession.stamp = JSON.stringify(draftBody());
  renderTrialWafers();
  noteStatus("저장본 복구 완료");
};
async function removeNote(id, rev) {
  await writeNote(id, rev, null);
  library.delete(id);
}
$("resetNote").onclick = async () => {
  if (!confirm("저장된 초안과 입력 내용을 삭제할까요?")) return;
  const key = trialKey,
    session = editSession,
    id = noteKey();
  await finishNoteWrites();
  if (session.rev) await removeNote(id, session.rev);
  draftsByLot.delete(key);
  if (key !== trialKey) return;
  trialKey = "";
  editSession = null;
  if (!trialCurrent.l) $("trialNewId").value = $("trialFoup").value = "";
  renderTrials();
};
function isPattern(item) {
  return item.id.startsWith("template/");
}
function sources() {
  const { profile, prior, l } = trialCurrent;
  const patterns = [...library.values()]
    .filter(
      (i) =>
        isPattern(i) &&
        i.body.profile === profile &&
        i.body.prior === (prior || ""),
    )
    .map((i) => [i.id, "템플릿 · " + i.body.label]);
  for (const e of values(state.experiments)) {
    if (!e.lot_scope || e.scope !== profile || !e.rows.length) continue;
    const source = state.lots[e.lots[0]];
    if ((source.snapshot?.prior || "") !== (prior || "")) continue;
    patterns.push([
      "exp/" + e.id,
      (e.status === "RETURNED" && l?.id === source.id
        ? "반려 후 재신청"
        : "실험 복제") +
        " · " +
        e.id +
        " / " +
        source.id,
    ]);
  }
  choices("librarySelect", patterns);
  $("loadPattern").disabled = !patterns.length;
}
function copyApplication(e) {
  const l = state.lots[e.lots[0]];
  return {
    profile: e.scope,
    prior: l.snapshot?.prior,
    title: e.title,
    objective: e.objective,
    rows: e.rows.map((r) => ({
      step: r.step,
      recipe: r.recipe,
      slots: r.target.map((uid) => e.slots[uid]),
    })),
  };
}
function usePattern(body) {
  if (!loadRows(body, true)) return;
  renderTrialWafers();
  setMatrixMode(true);
  saveSoon(true);
  $("trialForm").elements.namedItem("name").focus();
}
$("loadPattern").onclick = () => {
  const id = $("librarySelect").value;
  usePattern(
    id.startsWith("exp/")
      ? copyApplication(state.experiments[id.slice(4)])
      : library.get(id).body,
  );
};
$("savePattern").onclick = async () => {
  const d = draftBody(),
    label = $("patternLabel").value.trim();
  if (!label || !d.rows.length) throw Error("템플릿 이름과 조건을 입력하세요.");
  const err = validateTrialRows(trialRows());
  if (err) throw Error(err);
  const body = {
    ...d,
    label,
    name: "",
    lot: "",
    newId: "",
    carrier: "",
    slots: {},
    slotRev: 0,
  };
  const id = "template/" + label,
    old = library.get(id);
  if (old && !confirm("같은 이름의 템플릿을 교체할까요?")) return;
  const scope = run;
  const saved = await writeNote(id, old?.rev || "", body);
  if (scope !== run) return;
  library.set(id, saved);
  sources();
  $("librarySelect").value = id;
  noteStatus("템플릿 저장 완료 · " + label);
};
function batchList(changed) {
  if (changed) attachNote();
  sources();
  const { l, profile, prior } = trialCurrent;
  if (!l) return;
  const box = $("batchTargets");
  const others = values(state.lots).filter(
    (x) =>
      x.id !== l.id &&
      x.plan_rev === profile &&
      !terminalLot(x) &&
      (x.snapshot?.prior || "") === (prior || "") &&
      (profile === "FULL" || x.snapshot) &&
      !x.auto_split &&
      !x.sort_stops?.length &&
      !x.jobs.some((k) => state.jobs[k].eps),
  );
  const stamp = JSON.stringify(others.map((o) => [o.id, o.slot_rev, o.rev]));
  if (box.dataset.list === stamp && !changed) return;
  const checked = new Map(
    [...box.querySelectorAll("input:checked")].map((c) => [
      c.value,
      Number(c.dataset.rev),
    ]),
  );
  const changedTargets = [...checked].filter(
    ([id, rev]) => !others.some((l) => l.id === id && l.slot_rev === rev),
  );
  if (changedTargets.length)
    box.dataset.invalid = changedTargets.map(([id]) => id).join(", ");
  box.dataset.list = stamp;
  box.replaceChildren();
  if (!others.length)
    box.textContent = "같은 경로의 신청 가능한 다른 Lot이 없습니다.";
  if (box.dataset.invalid) {
    const alert = node(
      "span",
      "선택한 Lot의 상태 또는 Slot이 바뀌었습니다. " + box.dataset.invalid,
    );
    alert.className = "warning";
    alert.append(
      draftButton("목록 변경 확인", () => {
        delete box.dataset.invalid;
        alert.remove();
        showReview();
      }),
    );
    box.append(alert);
  }
  for (const dest of others) {
    const label = node("label", " " + dest.id + " · " + dest.qty + "장");
    const c = node("input", "");
    c.type = "checkbox";
    c.value = dest.id;
    c.checked = checked.has(dest.id);
    c.dataset.rev = dest.slot_rev;
    c.onchange = () => {
      $("preflight").open = true;
      showReview();
    };
    label.prepend(c);
    box.append(label);
  }
  showReview();
}
function selectedCopies() {
  return [...$("batchTargets").querySelectorAll("input:checked")]
    .map((c) => state.lots[c.value])
    .filter(Boolean);
}
function batchRequests(name) {
  if ($("batchTargets").dataset.invalid) {
    $("batchPanel").open = true;
    throw Error("추가 Lot 목록의 변경을 먼저 확인하세요.");
  }
  return selectedCopies().map((l) => ({
    id: name + "-" + l.id,
    lot: l.id,
    slot_rev: l.slot_rev,
  }));
}
function showReview() {
  if (!$("preflight").open || !trialCurrent) return;
  const d = draftBody(),
    rows = [];
  const lots = [trialCurrent.l, ...selectedCopies()];
  const steps = [...new Set(d.rows.map((r) => r.step))];
  for (const lot of lots) {
    const map = lot?.slot_map || d.slots;
    for (const [uid, slot] of Object.entries(map).sort((a, b) => a[1] - b[1])) {
      const line = {
        Lot: lot?.id || d.newId || "신규",
        Slot: slot,
        UID: lot ? uid : (d.newId ? d.newId + "-" : "") + uid,
      };
      for (const step of steps) {
        const r = d.rows.find((r) => r.step === step && r.slots.includes(slot));
        line[step] = r?.recipe || "미지정";
      }
      rows.push(line);
    }
  }
  const missing = lots.filter(
    (l) =>
      l &&
      d.rows.some((r) =>
        r.slots.some((k) => !Object.values(l.slot_map).includes(k)),
      ),
  );
  $("reviewSummary").textContent = missing.length
    ? "대상 Slot 누락 · " + missing.map((l) => l.id).join(", ")
    : lots.length +
      " Lot · 전체 " +
      rows.length +
      "장 · " +
      steps.length +
      "개 공정 · 미지정은 기존 조건 유지";
  $("reviewSummary").classList.toggle("warning", !!missing.length);
  table("reviewGrid", rows, ["Lot", "Slot", "UID", ...steps]);
}
$("preflight").ontoggle = showReview;

const deskGroups = [
  "전체",
  "작성 중",
  "승인 대기",
  "발행 대기",
  "공정 진행",
  "보류",
  "분석 가능",
  "완료",
  "보완 필요",
];
function openExperiment(e) {
  if (e.lot_scope) return openTrialEditor(state.lots[e.lots[0]], e);
  const id = e.lead || e.id;
  choices("exp", [[id]]);
  editorBase = null;
  page(2);
  $("exp").onchange();
  reveal("exp");
}
function openSaved(item) {
  const d = item.body;
  if (d.lot) {
    const l = state.lots[d.lot];
    if (!l) throw Error("Lot이 없습니다.");
    openTrialEditor(l, null, true);
  } else {
    openTrialEditor(null, null, true);
    $("trialProfile").value = d.profile;
    $("trialQty").value = Math.max(d.qty, ...d.rows.flatMap((r) => r.slots));
    $("trialPrior").value = d.prior;
    renderTrials();
    if (isPattern(item)) usePattern(d);
    else if (!$("trialForm").hidden) {
      setMatrixMode(true);
      reveal("trialForm");
    }
  }
}
async function refreshDesk() {
  if (!can("APPLY_LOT")) return;
  await finishNoteWrites();
  if (tab !== 6) return;
  await loadNotes();
  if (tab === 6) renderDesk();
}
function myWork() {
  const rows = [];
  for (const item of library.values()) {
    if (isPattern(item)) continue;
    const d = item.body;
    rows.push({
      id: d.name || "미입력",
      title: d.title || "제목 미입력",
      lots: [d.lot || d.newId || "신규 Lot"],
      status: "작성 중",
      tags: ["작성 중"],
      item,
      actions: [
        ["계속 작성", () => openSaved(item)],
        ["삭제", () => forget(item)],
      ],
    });
  }
  const linked = new Map();
  for (const p of state.publications) {
    if (p.published_ms > state.ms) continue;
    for (const key of p.experiments || [p.experiment])
      linked.set(key, (linked.get(key) || 0) + 1);
  }
  for (const e of values(state.experiments)) {
    if (e.pi !== user.actor) continue;
    const ids = e.issued_lots || e.lots,
      lots = ids.map((k) => state.lots[k]).filter(Boolean);
    const lead = state.experiments[e.lead];
    const signed = !!lead?.co_approvals?.[e.id];
    const awaitingJoint =
      e.joint && Object.keys(e.joint).some((k) => !e.co_approvals?.[k]);
    const phase = e.change?.status || e.status;
    const count = e.read_samples?.length || linked.get(e.id) || 0;
    const tags = [];
    const held = lots.filter((l) => l.holds.length);
    const done = lots.length && lots.every(terminalLot);
    let status =
      {
        DRAFT: "작성 중",
        RETURNED: "보완 필요",
        EXPIRED: "보완 필요",
        SUBMITTED: "배정 대기",
        RESERVED: "배정 대기",
        ALLOCATED: "승인 대기",
        REVIEW: "발행 대기",
        APPROVED: awaitingJoint ? "공동 승인 대기" : "발행 대기",
        JOINED:
          lead?.status === "APPROVED" && !signed
            ? "승인 대기"
            : "공동 발행 대기",
        REFERENCED: "관측 연결",
        CANCELLED: "철회",
        ISSUED:
          e.execution === "PARTIAL_END"
            ? "부분 종료"
            : done
              ? "완료"
              : lots.some((l) => l.lifecycle !== "CREATED")
                ? "공정 진행"
                : "투입 대기",
      }[phase] || phase;
    tags.push(status);
    if (status === "공동 승인 대기") tags.push("승인 대기");
    if (held.length) tags.push("보류");
    if (count) tags.push("분석 가능");
    const actions = [["실험 열기", () => openExperiment(e)]];
    if (count)
      actions.push([
        "결과 보기",
        () => {
          resetStudy();
          $("filterLot").value = $("filterUid").value = $("asof").value = "";
          $("sample").replaceChildren();
          choices("resultExp", [[e.id]]);
          page(3);
        },
      ]);
    if (e.lot_scope && e.rows.length)
      actions.push([
        "복제",
        () => {
          openSaved({
            id: "template/copy",
            body: { ...copyApplication(e), qty: Object.keys(e.slots).length },
          });
        },
      ]);
    const total = lots.reduce((n, l) => n + l.steps.length, 0);
    const completed = lots.reduce((n, l) => n + l.cursor, 0);
    rows.push({
      id: e.id,
      title: e.title,
      lots: ids,
      status:
        (e.change ? "변경 · " : "") + status + (held.length ? " · 보류" : ""),
      tags,
      count,
      actions,
      total,
      completed,
    });
  }
  return rows;
}
async function forget(item) {
  if (!confirm("저장본을 삭제하시겠습니까?")) return;
  await removeNote(item.id, item.rev);
  if (!isPattern(item)) {
    for (const [key, session] of draftsByLot)
      if (session.rev === item.rev) draftsByLot.delete(key);
    if (editSession?.rev === item.rev) {
      trialKey = "";
      editSession = null;
    }
  }
  renderDesk();
}
function renderDesk() {
  if (!can("APPLY_LOT")) return;
  const all = myWork();
  $("deskIntro").textContent =
    user.actor + " · " + run + " · 현재 운전에서 담당하는 실험과 초안";
  $("deskNew").disabled = state.status === "CLOSED";
  const selected = deskFilter || "전체";
  $("deskCounts").replaceChildren(
    ...deskGroups.map((label) => {
      const count = all.filter(
        (r) => label === "전체" || r.tags.includes(label),
      ).length;
      const b = draftButton(label, () => {
        deskFilter = label;
        renderDesk();
      });
      b.append(node("strong", count));
      b.setAttribute("aria-pressed", String(label === selected));
      return b;
    }),
  );
  const q = $("deskFind").value.trim().toLowerCase();
  const list = all.filter(
    (r) =>
      (selected === "전체" || r.tags.includes(selected)) &&
      [r.id, r.title, ...r.lots].some((x) => x.toLowerCase().includes(q)),
  );
  $("deskTitle").textContent = selected + " · " + list.length + "건";
  table(
    "deskRows",
    list.map((r) => ({
      실험: r.id,
      제목: r.title,
      Lot: "",
      상태: r.status,
      "공정 진도": "",
      "공개 관측": r.count != null ? r.count + "건" : "—",
      처리: "",
    })),
    ["실험", "제목", "Lot", "상태", "공정 진도", "공개 관측", "처리"],
    selected + q,
  );
  $("deskRows")
    .querySelectorAll("tbody tr")
    .forEach((tr, i) => {
      const r = list[i];
      for (const key of r.lots)
        tr.cells[2].append(
          state.lots[key]
            ? draftButton(key, () => openBoard(key))
            : node("span", key),
        );
      if (r.total) tr.cells[4].append(progressMark(r.id, r.completed, r.total));
      for (const pair of r.actions) tr.cells[6].append(draftButton(...pair));
    });
  const templates = [...library.values()].filter(isPattern);
  table(
    "deskTemplates",
    templates.map(({ body: d }) => ({
      이름: d.label,
      경로: d.profile,
      조건: d.rows.length,
      처리: "",
    })),
    ["이름", "경로", "조건", "처리"],
  );
  $("deskTemplates")
    .querySelectorAll("tbody tr")
    .forEach((tr, i) => {
      const item = templates[i];
      tr.cells[3].append(
        draftButton("신규 Lot에 적용", () => openSaved(item)),
        draftButton("삭제", () => forget(item)),
      );
    });
}
$("deskFind").oninput = renderDesk;
$("deskNew").onclick = () => openTrialEditor(null, null, true);
