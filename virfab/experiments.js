"use strict";
let doeContext = "",
  doeGeneration = 0,
  comparisonGeneration = 0;
const integerOptions = (n) =>
  Array.from({ length: n }, (_, i) => [String(i + 1)]);
function experimentField(text, input) {
  const label = node("label", text);
  label.append(input);
  return label;
}
function draftButton(label, fn) {
  const b = node("button", label);
  b.type = "button";
  b.onclick = fn;
  return b;
}
function invalidateDOE() {
  doeGeneration++;
  $("doeUse").disabled = true;
  $("doeTable").replaceChildren();
  const factors = [...$("doeFactors").children];
  const total = factors.reduce(
    (a, f) => a * f.querySelectorAll("input:checked").length,
    +$("doeRepeats").value,
  );
  $("doeNote").textContent = factors.length
    ? "선택한 조합과 반복에 " + total + "장이 필요합니다."
    : "인자를 추가하세요.";
  $("doeAdd").disabled = factors.length >= 4;
}
function addFactor(preferred) {
  const box = node("div", ""),
    levels = node("div", "");
  const choicesList = trialCurrent.steps
    .filter((k) => values(master.variants).some((v) => v.step === k))
    .map((k) => [k, k + " · " + master.steps[k].action_ko]);
  const step = optionsFor(choicesList);
  const used = [...$("doeFactors").querySelectorAll("select")].map(
    (s) => s.value,
  );
  step.value =
    [
      preferred,
      "M21.01",
      "M16.01",
      "M17.05",
      ...choicesList.map((c) => c[0]),
    ].find((k) => !used.includes(k) && choicesList.some((c) => c[0] === k)) ||
    step.value;
  const header = node("div", "");
  header.className = "row";
  header.append(
    experimentField("공정 인자", step),
    draftButton("인자 제외", () => {
      box.remove();
      invalidateDOE();
    }),
  );
  box.append(header, levels);
  $("doeFactors").append(box);
  levels.className = "doeLevels";
  step.onchange = () => {
    levels.replaceChildren();
    const k = step.value;
    const variants = values(master.variants).filter(
      (v) => v.step === k && (!trialCurrent.prior || v.id === "M15.SELECT@1"),
    );
    variants.sort(
      (a, b) =>
        Number(/\.(LOW|FGA)@1$/.test(b.id)) -
        Number(/\.(LOW|FGA)@1$/.test(a.id)),
    );
    const list = [
      [master.steps[k].recipe, "기본 POR"],
      ...variants.map((v) => [v.id, conditionName(v, true)]),
    ];
    list.forEach(([value, text], i) => {
      const input = node("input", "");
      input.type = "checkbox";
      input.value = value;
      input.checked = i < 2;
      levels.append(experimentField(text, input));
    });
    invalidateDOE();
  };
  step.onchange();
}
function prepareDOE(changed) {
  const key = JSON.stringify([trialKey, trialCurrent.steps]);
  if (!changed && key === doeContext) return;
  doeContext = key;
  const { l, uids, steps } = trialCurrent;
  $("doeBox").hidden = !values(master.variants).some((v) =>
    steps.includes(v.step),
  );
  $("doeFactors").replaceChildren();
  if ($("doeBox").hidden) return;
  const slots = uids
    .map((u, i) => l?.slot_map[u] ?? i + 1)
    .sort((a, b) => a - b);
  choices(
    "doeStart",
    slots.map((s) => [String(s)]),
  );
  $("doeStart").value = slots[0];
  choices("doeRepeats", integerOptions(uids.length));
  $("doeRepeats").value = "1";
  addFactor("M21.01");
}
$("doeAdd").onclick = () => addFactor();
$("doeBox").oninput = invalidateDOE;
$("doePreview").onclick = async () => {
  invalidateDOE();
  const revision = doeGeneration;
  const { l, profile, uids, prior } = trialCurrent;
  const factors = {};
  for (const row of $("doeFactors").children) {
    const k = row.querySelector("select").value;
    if (factors[k]) {
      $("doeNote").textContent = "한 공정은 하나의 인자로만 선택하세요.";
      return;
    }
    factors[k] = [...row.querySelectorAll("input:checked")].map(
      (input) => input.value,
    );
  }
  if (!Object.keys(factors).length || !/^\d+$/.test($("doeSeed").value)) {
    $("doeNote").textContent =
      "인자를 선택하고 배정 Seed에 음이 아닌 정수를 입력하세요.";
    return;
  }
  const q = {
    lot: l
      ? { id: l.id, slot_rev: l.slot_rev }
      : { profile, qty: uids.length, prior: !!prior },
    factors,
    seed: +$("doeSeed").value,
    shuffle: $("doeShuffle").checked,
    start: +$("doeStart").value,
    repeats: +$("doeRepeats").value,
  };
  try {
    const plan = await api("runs/" + encodeURIComponent(run) + "/doe", q);
    if (revision !== doeGeneration) return;
    $("doeNote").textContent =
      plan.combinations +
      "개 조합 × " +
      q.repeats +
      "회 · 배정 " +
      plan.assignments.length +
      "장 · 제외 " +
      plan.remaining +
      "장";
    table(
      "doeTable",
      plan.assignments.map((r) => ({
        Slot: r.slot,
        UID: r.uid,
        반복: r.block,
        조합: r.combination,
        ...r.recipes,
      })),
      ["Slot", "UID", "반복", "조합", ...plan.steps],
    );
    $("doeUse").disabled = false;
    $("doeUse").onclick = () => {
      if (revision !== doeGeneration) return;
      for (const row of plan.rows)
        for (const uid of row.target) {
          const old = trialDraft.get(row.step)?.get(uid);
          if (old && old !== row.recipe) {
            $("doeNote").textContent =
              uid +
              " · " +
              row.step +
              "의 초안과 충돌합니다. 해당 조건을 먼저 제외하세요.";
            return;
          }
        }
      for (const row of plan.rows) {
        if (!trialDraft.has(row.step)) trialDraft.set(row.step, new Map());
        for (const uid of row.target)
          trialDraft.get(row.step).set(uid, row.recipe);
      }
      $("trialStep").value = plan.steps[0];
      renderTrialWafers();
      $("doeUse").disabled = true;
      $("doeNote").textContent =
        "초안에 반영했습니다. 아래 조건을 확인하고 Lot 실험을 신청하세요.";
    };
  } catch (e) {
    if (revision === doeGeneration) $("doeNote").textContent = e.message;
  }
};

function invalidateComparison() {
  comparisonGeneration++;
  $("compareResult").hidden = true;
  $("compareBook").disabled = true;
  $("compareNote").textContent = "";
}
function resetExperiments() {
  doeContext = "";
  invalidateDOE();
  invalidateComparison();
  $("compareSources").replaceChildren();
  $("comparePanel").open = false;
}
function setupComparison() {
  for (const key of ["Step", "Metric"])
    choices(
      "compare" + key,
      [...$("study" + key).options].map((o) => [o.value, o.text]),
    );
  $("compareStep").value = "M21.01";
  $("compareMetric").value = "ss_mVdec";
  choices("compareMinimum", integerOptions(25));
  $("compareMinimum").value = "2";
}
function addSource() {
  invalidateComparison();
  const host = $("compareSources");
  if (host.children.length >= 25) return;
  const box = node("div", "");
  box.className = "row";
  const runs = optionsFor(
    [...$("runs").options].map((o) => [o.value]),
    run,
  );
  const lots = optionsFor([]),
    exp = optionsFor([]),
    time = node("input", "");
  time.type = "number";
  time.min = 0;
  time.placeholder = "현재";
  box.append(
    experimentField("운전", runs),
    experimentField("Lot", lots),
    experimentField("실험", exp),
    experimentField("공개 시점 (ms)", time),
    draftButton("제외", () => {
      box.remove();
      invalidateComparison();
    }),
  );
  host.append(box);
  let request = 0;
  runs.onchange = async () => {
    const ticket = ++request;
    lots.replaceChildren();
    exp.replaceChildren();
    time.value = "";
    const snap = await api("runs/" + encodeURIComponent(runs.value));
    if (!box.isConnected || ticket !== request) return;
    const taken = [...host.children]
      .filter(
        (o) => o !== box && o.querySelector("select").value === runs.value,
      )
      .map((o) => o.querySelectorAll("select")[1].value);
    const ids = Object.keys(snap.lots);
    for (const id of ids) lots.add(new Option(id, id));
    const first = ids.find((k) => !taken.includes(k));
    if (first) lots.value = first;
    lots.onchange = () => {
      exp.replaceChildren(new Option("전체", ""));
      for (const e of values(snap.experiments))
        if (e.lots.includes(lots.value) && e.status === "ISSUED")
          exp.add(new Option(e.id, e.id));
    };
    lots.onchange();
  };
  runs.onchange();
}
$("comparePanel").ontoggle = () => {
  if ($("comparePanel").open && !$("compareSources").children.length)
    addSource();
};
$("compareAdd").onclick = addSource;
$("compareInputs").oninput = $("compareSources").oninput = invalidateComparison;
$("compareLoad").onclick = async () => {
  invalidateComparison();
  const ticket = comparisonGeneration;
  const sources = [...$("compareSources").children].map((row) => {
    const [source, lot, experiment] = [...row.querySelectorAll("select")].map(
      (s) => s.value,
    );
    const time = row.querySelector("input").value;
    return {
      run: source,
      lot,
      ...(experiment ? { experiment } : {}),
      ...(time ? { as_of: +time } : {}),
    };
  });
  if (!sources.length || sources.some((s) => !s.lot)) {
    $("compareNote").textContent = "각 비교 대상의 운전과 Lot을 선택하세요.";
    return;
  }
  const q = {
    sources,
    step: $("compareStep").value,
    metric: $("compareMetric").value,
    minimum: +$("compareMinimum").value,
  };
  $("compareNote").textContent = "공개 실적을 대조하고 있습니다.";
  try {
    const r = await api("compare", q);
    if (ticket !== comparisonGeneration) return;
    showComparison(r);
    $("compareBook").disabled = false;
    $("compareBook").onclick = async () => {
      const snapshot = sources.map((spec, i) => ({
        ...spec,
        as_of: r.sources[i].as_of,
      }));
      const blob = await api("compare.xlsx", { ...q, sources: snapshot });
      if (ticket !== comparisonGeneration) return;
      const a = node("a", "");
      a.download = "VirtualFab-" + q.step + "-" + q.metric + ".xlsx";
      a.href = URL.createObjectURL(blob);
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    };
  } catch (e) {
    if (ticket === comparisonGeneration)
      $("compareNote").textContent = e.message;
  }
};
const qualityNum = (x) => (Number.isFinite(x) ? Number(x.toPrecision(6)) : "—");
function qualityTable(id, rows) {
  table(id, rows, rows.length ? Object.keys(rows[0]) : []);
}
function showComparison(r) {
  $("compareResult").hidden = false;
  $("compareNote").textContent = [
    r.step,
    $("compareMetric").selectedOptions[0].text,
    ...r.warnings,
  ].join(" · ");
  qualityTable(
    "compareSummary",
    r.sources.map((s) => ({
      번호: s.index,
      운전: s.run,
      Lot: s.lot,
      실험: s.experiment || "전체",
      Wafer: s.wafers,
      "수율 (%)": qualityNum(s.yield_pct),
      "Δ (%p)": qualityNum(s.delta_pp),
      PASS: s.passed,
      유효: s.valid,
      HOLD: s.held,
      모델: s.model,
      경로: s.plan,
      Seed: s.seed,
      시점: s.as_of,
      기준: s.master,
      설정: s.settings,
    })),
  );
  const groups = r.sources
    .flatMap((s) => s.groups)
    .sort((a, b) => (b.yield_pct ?? -1) - (a.yield_pct ?? -1));
  qualityTable(
    "compareGroups",
    groups.map((g) => ({
      조합: g.id,
      "동일 UID 최고": g.matched_best ? "최고" : "—",
      "동일 UID 비교군": g.matched_peers || "—",
      "Lot 내 후보": g.best ? "최고" : g.eligible ? "비교 가능" : "제외",
      Recipe: g.recipe,
      Wafer: g.wafers,
      "수율 (%)": qualityNum(g.yield_pct),
      "Δ (%p)": qualityNum(g.lift_pp),
      불량: g.valid - g.passed,
      HOLD: g.held,
      변경: g.profile,
      주의: g.notes.join(" · "),
    })),
  );
  qualityTable(
    "comparePairs",
    r.pairs.map((p) => ({
      기준: p.ref,
      비교: p.exp,
      UID: p.uid,
      "평균 차이": qualityNum(p.delta),
      "수율 차이 (%p)": qualityNum(p.delta_pp),
      "다른 조건 변경": p.changed_other ? "있음" : "없음",
    })),
  );
  $("qualityDetail").hidden = !groups.length;
  if (!groups.length) return;
  choices(
    "qualityGroup",
    groups.map((g) => [g.id, g.id + " · " + g.profile]),
  );
  $("qualityGroup").value = groups[0].id;
  $("qualityGroup").onchange = () => {
    const g = groups.find((g) => g.id === $("qualityGroup").value);
    const src = r.sources.find((s) => s.groups.includes(g));
    const c = g.cap,
      d = g.chart;
    $("qualityNote").textContent = [
      src.run,
      src.lot,
      g.profile,
      ...g.notes,
    ].join(" · ");
    qualityTable("qualityCaps", [
      {
        Die: c.n,
        제외: c.excluded,
        평균: qualityNum(c.die_mean),
        표준편차: qualityNum(c.sd),
        LSL: c.lsl,
        USL: c.usl,
        Cp: qualityNum(c.cp),
        Cpk: qualityNum(c.cpk),
        Cpl: qualityNum(c.cpl),
        Cpu: qualityNum(c.cpu),
        "관리 이탈": d.ucl == null ? "—" : d.alerts,
      },
    ]);
    $("qualityPlots").replaceChildren();
    qualityPlot("I · Wafer 평균", d.points, "value", d.lcl, d.center, d.ucl);
    qualityPlot(
      "MR · 인접 평균 차이",
      d.points,
      "mr",
      d.mr_ucl == null ? null : 0,
      d.mr_mean,
      d.mr_ucl,
    );
    qualityTable(
      "qualityPoints",
      d.points.map((p) => ({
        UID: p.uid,
        "측정 ms": p.measured_ms,
        평균: qualityNum(p.value),
        MR: qualityNum(p.mr),
        이탈: p.alarm || "—",
      })),
    );
    qualityTable(
      "qualityReasons",
      Object.entries(g.reasons)
        .sort((a, b) => b[1] - a[1])
        .map(([k, n]) => ({
          사유: k,
          Die: n,
          "유효 대비 (%)": qualityNum((100 * n) / g.valid),
        })),
    );
    qualityTable(
      "qualitySpots",
      g.hotspots.map((p) => ({
        사유: p.reason,
        X: p.x,
        Y: p.y,
        횟수: p.count,
      })),
    );
    qualityTable(
      "qualityTrace",
      src.wafers_detail
        .filter((w) => w.group === g.id)
        .map((w) => ({
          UID: w.uid,
          "수율 (%)": qualityNum(w.yield_pct),
          사유: w.failures,
          실험: w.experiments,
          장비: w.tool,
          작업: w.job,
          EPS: w.eps,
          표본: w.sample,
          Lg: w.Lg,
          열처리전SS: w.sspre,
          열처리후SS: w.sspost,
          최종SS: w.ss_mVdec,
        })),
    );
  };
  $("qualityGroup").onchange();
}
function qualityPlot(title, points, field, lo, mid, hi) {
  const ctx = studyCanvas("qualityPlots", title);
  const vals = [lo, mid, hi, ...points.map((p) => p[field])].filter(
    Number.isFinite,
  );
  if (!vals.length) {
    ctx.fillText("유효한 관측값이 없습니다.", 12, 64);
    return;
  }
  const min = Math.min(...vals),
    max = Math.max(...vals),
    span = max - min || 1;
  const y = (v) => (max === min ? 115 : 210 - (180 * (v - min)) / span);
  ctx.font = "11px system-ui";
  for (const [k, v] of [
    ["UCL", hi],
    ["CL", mid],
    ["LCL", lo],
  ]) {
    if (v == null) continue;
    ctx.strokeStyle = k === "CL" ? "#087869" : "#c84d3b";
    ctx.beginPath();
    ctx.moveTo(14, y(v));
    ctx.lineTo(250, y(v));
    ctx.stroke();
    ctx.fillText(k + " " + qualityNum(v), 258, y(v) + 3);
  }
  let prev = null;
  points.forEach((p, i) => {
    const x = points.length === 1 ? 132 : 14 + (236 * i) / (points.length - 1);
    if (i % Math.ceil(points.length / 8) === 0)
      ctx.fillText(String(i + 1), x - 3, 233);
    if (p[field] == null) {
      prev = null;
      return;
    }
    const py = y(p[field]);
    if (prev) {
      ctx.strokeStyle = "#48779a";
      ctx.beginPath();
      ctx.moveTo(...prev);
      ctx.lineTo(x, py);
      ctx.stroke();
    }
    ctx.fillStyle =
      hi != null && (p[field] > hi || p[field] < lo) ? "#c84d3b" : "#15476b";
    ctx.beginPath();
    ctx.arc(x, py, 3, 0, Math.PI * 2);
    ctx.fill();
    prev = [x, py];
  });
  ctx.fillText(
    hi == null
      ? "측정 순서 · 관리한계 미산출"
      : "측정 순서 · 빨간 점은 관리한계 이탈",
    14,
    256,
  );
}
