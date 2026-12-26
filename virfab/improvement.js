"use strict";

// Keep the simulated cohort, proposed slot assignments and published observations separate.
const improvementView = (() => {
  let report,
    trial,
    preview,
    screenQuery,
    planQuery,
    generation = 0;
  const fmt = (n, d = 3) =>
    n == null ? "—" : n.toLocaleString("ko-KR", { maximumFractionDigits: d });
  const pct = (n) => (n == null ? "—" : fmt(n) + "%");
  const delta = (n) => (n == null ? "—" : (n > 0 ? "+" : "") + fmt(n, 5));
  const name = (k) =>
    ({
      SS: "SS",
      VTH: "Vth",
      ION: "Ion",
      IOFF: "Ioff",
      IG: "Ig",
      OTHER: "기타",
    })[k];
  const endpoint = (path) =>
    "runs/" + encodeURIComponent(run) + "/yield-" + path;
  const recipeText = (o) =>
    Object.entries(o)
      .map(([k, v]) => k + " " + (master.steps[k].recipe === v ? "POR" : v))
      .join(" / ") || "POR";
  const stats = (r) => ({
    "SS (mV/dec)": fmt(r.ss_mVdec),
    "Vth (V)": fmt(r.vth_V, 5),
    "Ion (µA)": fmt(r.ion_uA),
    "Ioff (pA)": fmt(r.ioff_pA),
    "Ig (pA)": fmt(r.ig_pA),
  });
  function show(id, rows) {
    if (rows.length) table(id, rows, Object.keys(rows[0]), id);
    else $(id).replaceChildren();
  }
  function reset() {
    generation++;
    report = trial = preview = screenQuery = planQuery = null;
  }
  function clearPlan() {
    generation++;
    preview = planQuery = null;
    $("labSlots").replaceChildren();
    $("labPlanStatus").textContent = "";
    $("labPreview").disabled = false;
    $("labApply").disabled = true;
    $("labDownload").disabled = false;
    $("labAuditSave").disabled =
      !report.verification ||
      !$("labThreshold").checkValidity() ||
      !$("labThreshold").value;
    if (!trial) return;
    const k = Object.keys(arm()).length,
      n = 2 ** k * +$("labRepeat").value;
    const fresh = !$("labLot").value;
    $("labStart").disabled = fresh;
    if (fresh) $("labStart").value = 1;
    $("labNeed").textContent =
      "POR 포함 " +
      2 ** k +
      "개 조합 × " +
      $("labRepeat").value +
      "회 = " +
      n +
      "장 · 반복 내 무작위 배정 · " +
      (fresh
        ? "배정 수량으로 FULL Lot을 새로 신청합니다."
        : "대상 Lot의 미착수 공정과 Slot을 확인합니다.");
  }
  function clearResults() {
    trial = screenQuery = null;
    clearPlan();
    $("labResults").hidden = true;
    $("labRun").disabled = false;
    $("labStatus").textContent = "";
    const y = report.totals.yield_pct,
      goal = $("labTarget").valueAsNumber;
    const needed = Math.max(
      0,
      Math.ceil((goal * report.totals.valid) / 100 - 1e-9) -
        report.totals.passed,
    );
    const single =
      report.reasons.find((r) => r.reason === report.filters.reason)?.single ||
      0;
    $("labDownload").disabled =
      !Number.isFinite(goal) || goal < 0 || goal > 100;
    $("labGap").textContent =
      (y == null
        ? "유효 Die 없음"
        : !Number.isFinite(goal) || goal < 0 || goal > 100
          ? "목표 수율 범위는 0~100%입니다."
          : y >= goal
            ? "목표 수율 도달"
            : "목표까지 " +
              fmt(goal - y) +
              "%p · 추가 PASS " +
              fmt(needed) +
              "개 필요") +
      " · 불량 Die " +
      fmt(report.diagnosis.affected) +
      "개 중 단독 " +
      fmt(single) +
      "개 · 제안 조건은 가상 모델의 검증 후보입니다.";
  }
  function defaults() {
    clearResults();
    const d = report.diagnosis;
    const steps = [
      ...new Set(d.options.map((k) => master.variants[k].step)),
    ].sort();
    $("labOptions").replaceChildren();
    for (let i = 0; i < 3; i++) {
      const card = node("div", ""),
        step = node("select", ""),
        recipe = node("select", ""),
        note = node("small", "");
      step.setAttribute("aria-label", "후보 공정 " + (i + 1));
      recipe.setAttribute("aria-label", "변경 Recipe " + (i + 1));
      card.append(node("strong", "공정 " + (i + 1)), step, recipe, note);
      $("labOptions").append(card);
      step.add(new Option("선택 안 함", ""));
      for (const k of steps)
        step.add(new Option(k + " · " + master.steps[k].action_ko, k));
      step.value = d.suggestions[i]?.step || "";
      recipe.onchange = () => {
        clearResults();
        note.textContent =
          d.suggestions.find((h) => h.recipe === recipe.value)?.why ||
          (recipe.value
            ? "등록한 물성 조건입니다. 다른 특성 변화도 확인하세요."
            : "한 공정에서 변경 조건 하나를 고릅니다.");
      };
      step.onchange = () => {
        recipe.replaceChildren();
        recipe.disabled = !step.value;
        for (const k of d.options.filter(
          (k) => master.variants[k].step === step.value,
        ))
          recipe.add(new Option(conditionName(master.variants[k], true), k));
        const hint = d.suggestions.find((h) => h.step === step.value);
        if (hint) recipe.value = hint.recipe;
        recipe.onchange();
      };
      step.onchange();
    }
  }
  function toolLabel(t) {
    const event = {
      PARTICLE: "Particle " + t.magnitude + "%",
      TEMPERATURE: "온도 " + t.magnitude + " °C",
      MEASUREMENT: "계측 실패",
    }[t.event];
    return [
      t.step,
      t.tool,
      t.offset_pct == null ? "" : delta(t.offset_pct) + "%",
      event,
      t.interruptions ? "중단 " + t.interruptions + "회" : "",
      t.rewash ? "재세정" : "",
    ]
      .filter(Boolean)
      .join(" ");
  }
  function audit() {
    const v = report.verification;
    $("labAuditTitle").textContent = v
      ? "발행 " +
        v.version +
        "차 · 조건 일치 " +
        v.matched +
        " / " +
        v.planned +
        "장 · 명시적 POR " +
        v.baseline +
        "장"
      : "검증할 발행 조건을 선택하세요.";
    const threshold = $("labThreshold").valueAsNumber;
    const valid =
      Number.isFinite(threshold) && threshold >= 0 && threshold <= 100;
    $("labAuditSave").disabled = !v || !valid;
    const complete = v && v.matched === v.planned;
    show(
      "labActual",
      (v?.rows || []).map((r) => ({
        "실행 조합": r.por ? "기준 POR" : recipeText(r.recipes),
        배정: r.planned,
        일치: r.wafers,
        목표:
          r.yield_pct == null || !valid
            ? "—"
            : r.yield_pct >= threshold
              ? "도달"
              : "미달",
        수율: pct(r.yield_pct),
        "증감 (%p)": delta(r.delta_pp),
        [name(report.filters.reason) + " 불량률"]: pct(r.failure_pct),
        "수율 양측 p": fmt(r.p, 5),
        검정: r.method,
        ...stats(r),
      })),
    );
    $("labAuditNote").textContent = v
      ? [
          complete
            ? "조회 범위의 실적 대조 완료"
            : "잠정 결과 · 미공개, 기간 제외 또는 불일치 Wafer를 확인하세요.",
          !v.baseline ? "모든 공정에 POR를 명시한 유효 기준군이 없습니다." : "",
          v.incident_wafers
            ? "공정 이상·중단·재세정 이력 " +
              v.incident_wafers +
              "장 · 장비 이력을 함께 확인하세요."
            : "",
          v.other
            ? "다른 공정 조건 변경 " +
              v.other +
              "장 · 단독 효과 해석에 주의하세요."
            : "",
          "일치한 유효 Wafer만 집계합니다. 각 군 3장 이상일 때 Wafer 수율로 양측 순열 검정을 합니다. 다중비교·Lot 내 상관 미보정.",
        ].join(" ")
      : "발행한 Lot 실험의 M23 공개 후 UID별로 배정과 실행 조건을 대조할 수 있습니다.";
    show(
      "labEvidence",
      (v?.audit || []).map((r) => ({
        UID: r.uid,
        검증: r.status,
        수율: pct(r.yield_pct),
        "발행 조건": recipeText(r.expected),
        "실제 조건": Object.keys(r.actual).length ? recipeText(r.actual) : "—",
        "다른 조건": Object.keys(r.other).length ? recipeText(r.other) : "없음",
        "장비 이력": r.equipment.map(toolLabel).join(" / ") || "—",
      })),
    );
  }
  $("labThreshold").oninput = audit;
  function open(r) {
    if (report === r) return;
    reset();
    report = r;
    $("labGoal").textContent =
      name(r.filters.reason) +
      " 개선 후보 · 실측 수율 " +
      pct(r.totals.yield_pct);
    $("labTarget").value = $("labThreshold").value = 99;
    defaults();
    audit();
  }
  function arm() {
    return trial.rows.find((r) => String(r.combination) === $("labArm").value)
      .changes;
  }
  function renderTrial() {
    const best = trial.rows[0];
    $("labBest").textContent =
      "모의 계산 · " +
      (trial.model === trial.base_model ? trial.model : trial.base_model + " + " + trial.model) +
      " · 최고 수율 " +
      pct(best.yield_pct) +
      " · " +
      (best.meets ? "목표 도달" : "목표 미달");
    show(
      "labTable",
      trial.rows.map((r) => ({
        조합: r.combination,
        "변경 조건": Object.values(r.changes).join(" + ") || "기준 POR",
        "모의 수율": pct(r.yield_pct),
        "증감 (%p)": delta(r.delta_pp),
        "개선 장수": r.improved + " / " + trial.cohort,
        [name(trial.reason) + " 불량률"]: pct(r.failure_pct),
        목표: r.meets == null ? "—" : r.meets ? "도달" : "미달",
        "악화 항목": r.worse.map(name).join(", ") || "없음",
        ...stats(r),
      })),
    );
    const options = trial.rows
      .filter((r) => Object.keys(r.changes).length)
      .map((r) => [
        String(r.combination),
        "조합 " + r.combination + " · " + Object.values(r.changes).join(" + "),
      ]);
    choices("labArm", options);
    $("labArm").value = options[0][0];
    const lots = values(state.lots).filter(
      (l) =>
        ["CREATED", "ACTIVE", "STORED", "RECEIVED", "FAB_OUT"].includes(
          l.lifecycle,
        ) && l.steps.includes("M23.01"),
    );
    choices("labLot", [
      ["", "신규 FULL Lot"],
      ...lots.map((l) => [l.id, l.id + " · " + l.qty + "장"]),
    ]);
    $("labLot").value = "";
    $("labRepeat").value = 3;
    $("labSeed").value = 101;
    $("labResults").hidden = false;
    clearPlan();
  }
  $("labDefaults").onclick = defaults;
  $("labTarget").oninput = clearResults;
  $("labDesign").oninput = clearPlan;
  $("labRun").onclick = async () => {
    clearResults();
    const changes = {};
    const status = $("labStatus");
    for (const card of $("labOptions").children) {
      const [step, recipe] = card.querySelectorAll("select");
      if (!step.value) continue;
      if (changes[step.value]) {
        status.textContent = "공정을 중복 선택했습니다.";
        return;
      }
      changes[step.value] = recipe.value;
    }
    if (!Object.keys(changes).length) {
      status.textContent = "변경할 공정을 선택하세요.";
      return;
    }
    const target = $("labTarget").valueAsNumber;
    if (!Number.isFinite(target) || target < 0 || target > 100) {
      status.textContent = "목표 수율을 확인하세요.";
      return;
    }
    const token = generation,
      q = { changes, reason: report.filters.reason, target };
    status.textContent = "같은 가상 Wafer를 각 조합으로 계산 중…";
    $("labRun").disabled = true;
    try {
      const r = await api(endpoint("screen"), q);
      if (token !== generation) return;
      trial = r;
      screenQuery = q;
      status.textContent = r.rows.length + "개 조합 계산 완료";
      $("labRun").disabled = false;
      renderTrial();
    } catch (e) {
      if (token === generation) {
        status.textContent = e.message;
        $("labRun").disabled = false;
      }
    }
  };
  $("labPreview").onclick = async () => {
    clearPlan();
    const status = $("labPlanStatus"),
      token = generation;
    const lot = state.lots[$("labLot").value],
      changes = arm(),
      repeats = $("labRepeat").valueAsNumber,
      start = $("labStart").valueAsNumber,
      seed = $("labSeed").valueAsNumber,
      qty = repeats * 2 ** Object.keys(changes).length;
    if (
      ![start, seed, repeats].every(Number.isSafeInteger) ||
      seed < 0 ||
      repeats < 1 ||
      start < 1 ||
      start > 25 ||
      qty > 25
    ) {
      status.textContent =
        "시작 Slot, 반복 수, 배정 Seed를 확인하세요. Lot당 최대 25장입니다.";
      return;
    }
    if ($("labLot").value && !lot) {
      status.textContent = "대상 Lot을 다시 선택하세요.";
      return;
    }
    const q = {
      changes,
      start,
      seed,
      repeats,
      lot: lot
        ? { id: lot.id, slot_rev: lot.slot_rev }
        : { qty, profile: "FULL", prior: false },
    };
    $("labPreview").disabled = true;
    try {
      const r = await api(endpoint("plan"), q);
      if (token !== generation) return;
      preview = r;
      planQuery = q;
      show(
        "labSlots",
        r.assignments.map((a) => ({
          Slot: a.slot,
          UID: a.uid,
          반복: a.block,
          "배정 조합": a.combination,
          ...a.recipes,
        })),
      );
      status.textContent =
        r.assignments.length +
        "장 배정 · 제외 " +
        r.remaining +
        "장 · " +
        (can("APPLY_LOT")
          ? "초안을 옮긴 후 신청과 승인을 진행하세요."
          : "신청에는 ENGR 권한이 필요합니다.");
      $("labApply").disabled = !can("APPLY_LOT") || state.status === "CLOSED";
      if (state.status === "CLOSED")
        status.textContent = "종료한 Run에서는 배정만 확인할 수 있습니다.";
    } catch (e) {
      if (token === generation) status.textContent = e.message;
    } finally {
      if (token === generation) $("labPreview").disabled = false;
    }
  };
  $("labApply").onclick = async () => {
    if (!preview || !can("APPLY_LOT") || state.status === "CLOSED") return;
    const token = generation,
      status = $("labPlanStatus");
    $("labApply").disabled = true;
    try {
      const checked = await api(endpoint("plan"), planQuery);
      if (token !== generation) return;
      if (JSON.stringify(checked.rows) !== JSON.stringify(preview.rows))
        throw Error("배정이 변경됐습니다. 다시 조회하세요.");
      const { lot } = planQuery;
      const existing = lot.id ? state.lots[lot.id] : null;
      if (lot.id && existing?.slot_rev !== lot.slot_rev)
        throw Error("Lot 상태를 새로 조회하세요.");
      if (!existing) {
        $("trialQty").value = lot.qty;
        $("trialProfile").value = "FULL";
      }
      openTrialEditor(existing);
      if (
        $("trialForm").hidden ||
        editSession.failed ||
        editSession.sending ||
        (existing
          ? trialCurrent.l?.id !== lot.id
          : trialCurrent.l ||
            trialCurrent.profile !== "FULL" ||
            trialCurrent.uids.length !== lot.qty)
      )
        throw Error("대상 Lot 또는 신청 초안을 확인하세요.");
      const conflict = validateTrialRows(checked.rows);
      if (conflict) throw Error(conflict);
      if (hasDraft(draftBody()))
        throw Error(
          "작성 중인 초안이 있어 반영하지 않았습니다. ECO에서 기존 초안을 먼저 확인하세요.",
        );
      for (const row of checked.rows) {
        if (!trialDraft.has(row.step)) trialDraft.set(row.step, new Map());
        for (const u of row.target) trialDraft.get(row.step).set(u, row.recipe);
        editSession.columns.add(row.step);
      }
      const form = $("trialForm").elements;
      form.namedItem("title").value ||= name(trial.reason) + " 수율 개선 실험";
      form.namedItem("objective").value ||=
        "목표 수율 " +
        trial.target +
        "% · POR 대비 " +
        recipeText(planQuery.changes) +
        " 검증 · 배정 Seed " +
        planQuery.seed;
      $("trialStep").value = checked.steps[0];
      renderTrialWafers();
      setMatrixMode(true);
      $("yiPanel").close();
      reveal(existing ? "trialForm" : "trialPanel");
    } catch (e) {
      if (token === generation) {
        status.textContent = e.message;
        $("labApply").disabled = false;
      }
    }
  };
  async function save(auditOnly) {
    const token = generation,
      button = $(auditOnly ? "labAuditSave" : "labDownload");
    const status = $(auditOnly ? "labAuditNote" : "labStatus");
    const q = {
      filters: report.filters,
      target: $(auditOnly ? "labThreshold" : "labTarget").valueAsNumber,
      screen: auditOnly ? null : screenQuery,
      plan: auditOnly ? null : planQuery,
    };
    button.disabled = true;
    try {
      const blob = await api(endpoint("experiment.xlsx"), q);
      if (token !== generation) return;
      const a = node("a", "");
      a.href = URL.createObjectURL(blob);
      a.download =
        run +
        "_" +
        report.as_of_ms +
        "ms_" +
        (auditOnly ? "verification" : "experiment") +
        ".xlsx";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    } catch (e) {
      if (token === generation) status.textContent = e.message;
    } finally {
      if (token === generation) button.disabled = false;
    }
  }
  $("labDownload").onclick = () => save(false);
  $("labAuditSave").onclick = () => save(true);
  return { open, reset };
})();
