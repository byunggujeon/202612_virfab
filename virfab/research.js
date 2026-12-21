"use strict";

$("responseChoice").onchange = () => {
  $("modelSettings").hidden = !$("responseChoice").value;
};

function planTemplates() {
  const box = $("copyPlanBox"),
    { l, steps, prior, uids } = trialCurrent;
  const groups = new Map();
  if (!prior)
    for (const job of values(state.jobs)) {
      if (
        !job.eps ||
        job.state === "CANCELLED" ||
        job.recipe === master.steps[job.step].recipe ||
        !steps.includes(job.step) ||
        job.arm ||
        job.lot === l?.id
      )
        continue;
      const source = job.experiment + " · " + job.lot;
      if (!groups.has(source)) groups.set(source, new Map());
      groups.get(source).set(job.step, job.recipe);
    }
  box.hidden = !groups.size;
  choices(
    "copyPlan",
    [...groups.keys()].map((x) => [x]),
  );
  $("copyPlanAction").onclick = () => {
    const plan = groups.get($("copyPlan").value);
    if (!plan?.size) return;
    for (const [k, v] of plan)
      for (const id of l?.trial_ids || []) {
        const e = state.experiments[id];
        if (
          [...trialLive, "ISSUED"].includes(e.status) &&
          e.rows.some((r) => r.step === k && r.recipe !== v)
        )
          throw Error(k + " · 기존 실험과 충돌합니다.");
      }
    if (
      !confirm(
        [...plan].map(([k, v]) => k + " · " + v).join("\n") +
          "\n해당 공정의 작성 중인 조건을 모두 바꿀까요?",
      )
    )
      return;
    for (const [k, v] of plan)
      trialDraft.set(k, new Map(uids.map((u) => [u, v])));
    $("trialStep").value = [...plan.keys()][0];
    renderTrialWafers();
  };
}

function renderAmendment(l, e) {
  const box = $("trialChange"),
    c = e.change,
    owner = user.actor === e.pi;
  const route = l.trial_route || l.steps;
  const steps = route.filter((k) => {
    if (
      route.indexOf(k) !== route.lastIndexOf(k) ||
      (master.steps[k].mode === "H" && !e.rows.some((r) => r.step === k)) ||
      (l.snapshot?.prior && k !== "M15.05")
    )
      return false;
    const gate =
      ["M20.02", "M21.01"].includes(k) && route.includes("M20.01")
        ? "M20.01"
        : k;
    if (k === "M23.01" && l.transfer && l.lifecycle !== "RECEIVED")
      return false;
    return state.jobs[l.id + "/" + gate]?.state === "PLANNED";
  });
  const context = JSON.stringify([
    run,
    e.id,
    e.rev,
    ...l.trial_ids.map((id) => state.experiments[id].rev),
    steps,
    state.status,
    user.actor,
  ]);
  $("trialEdit").hidden = e.status !== "ISSUED" && !e.trial_history;
  if (context === box.dataset.key) return;
  box.dataset.key = context;
  box.replaceChildren();
  const actions = node("div", "");
  actions.className = "row";
  const log = [];
  const statuses = {
    ISSUED: "발행",
    CONFIRMED: "철회 확정",
    CANCELLED: "요청 취소",
    RETURNED: "반려",
    SUBMITTED: "배정 대기",
    ALLOCATED: "승인 대기",
    APPROVED: "발행 대기",
    REVIEW: "철회 검토",
  };
  for (const record of [
    ...(e.trial_history || []),
    ...(c ? [c] : []),
  ].reverse())
    for (const edit of record.edits)
      log.push({
        개정: record.version,
        상태: statuses[record.status],
        공정: edit.step,
        UID: edit.uid,
        기존: edit.before || "미지정",
        변경:
          edit.after || (edit.action === "DETACH" ? "공유 유지" : "POR 복귀"),
        사유: record.reason,
        신청: record.author,
        배정: record.allocator,
        승인: record.approval?.actor,
        처리: record.closed_by,
        시각: record.closed_ms ?? record.ms,
        의견: record.feedback,
      });
  table("trialLog", log, [
    "개정",
    "상태",
    "공정",
    "UID",
    "기존",
    "변경",
    "사유",
    "신청",
    "배정",
    "승인",
    "처리",
    "시각",
    "의견",
  ]);
  function action(label, op, fn, allowed = true) {
    const b = node("button", label);
    b.type = "button";
    b.disabled = !allowed || !can(op) || state.status === "CLOSED";
    b.onclick = fn;
    actions.append(b);
  }
  if (c) {
    box.append(
      node(
        "p",
        "개정 " +
          c.version +
          " · " +
          statuses[c.status] +
          " · " +
          c.reason +
          " · 대상 공정은 검토 완료까지 대기합니다.",
      ),
      actions,
    );
    if (c.status === "SUBMITTED")
      action("개정 배정", "ALLOCATE", () =>
        change("ALLOCATE", e, { reservation_rev: e.rev, assignments: c.rows }),
      );
    if (c.status === "ALLOCATED")
      action(
        "개정 승인",
        "APPROVE",
        () =>
          change("APPROVE", e, { content_hash: c.hash, decision: "APPROVE" }),
        owner,
      );
    if (c.status === "APPROVED")
      action(
        "개정 발행",
        "ISSUE",
        () =>
          confirm("변경된 지시를 발행할까요?") &&
          change("ISSUE", e, {
            approval_ids: [c.hash],
            expected_revs: c.job_revs,
          }),
      );
    if (c.status === "REVIEW")
      action(
        "철회 확정",
        "CONFIRM_CANCEL",
        () =>
          confirm("선택한 Wafer의 실험만 철회할까요?") &&
          change("CONFIRM_CANCEL", e, {
            approvals: [c.hash],
            job_revs: c.job_revs,
          }),
      );
    action(
      "변경 반려",
      "RETURN",
      () => {
        const feedback = prompt("반려 사유");
        if (feedback?.trim()) return change("RETURN", e, { feedback });
      },
      owner || user.roles.includes("PNA"),
    );
    action(
      "변경 요청 취소",
      "CANCEL",
      () => change("CANCEL", e, { scope: "ALL" }),
      owner,
    );
    return;
  }
  if (e.status !== "ISSUED" || !owner || !steps.length) {
    box.append(node("p", "신청자만 미착수 공정의 조건을 변경할 수 있습니다."));
    return;
  }
  const step = optionsFor(
    steps.map((k) => [k, k + " · " + master.steps[k].action_ko]),
    e.rows.find((r) => steps.includes(r.step))?.step || steps[0],
  );
  step.id = "amendStep";
  const why = node("input", "");
  why.placeholder = "변경 사유";
  why.id = "amendReason";
  const grid = node("div", "");
  grid.className = "uidGrid scroll";
  grid.id = "amendGrid";
  const fields = node("div", "");
  fields.className = "row";
  fields.append(step, why);
  box.append(
    node(
      "p",
      "변경할 Wafer만 선택하세요. 철회 시 다른 실험이 공유하는 조건은 유지하고, 나머지는 기본 POR로 복귀합니다.",
    ),
    fields,
    grid,
    actions,
  );
  function populate() {
    grid.replaceChildren();
    actions.replaceChildren();
    const k = step.value;
    const patch = {},
      impact = {};
    for (const uid of l.uids) {
      const old = e.rows.find(
        (r) => r.step === k && r.target.includes(uid),
      )?.recipe;
      const shared = l.trial_ids
        .map((id) => state.experiments[id])
        .filter(
          (x) => x.id !== e.id && [...trialLive, "ISSUED"].includes(x.status),
        )
        .flatMap((x) => x.rows)
        .find((r) => r.step === k && r.target.includes(uid));
      const label = node(
        "label",
        uid + " · " + (old || "미지정") + (shared ? " · 공유" : ""),
      );
      const opts = [
        ["", "유지"],
        ...(old ? [["withdraw", "이 신청에서 철회"]] : []),
        ...[
          [master.steps[k].recipe, "기본 POR"],
          ...values(master.variants)
            .filter(
              (v) =>
                v.step === k && (!l.snapshot?.prior || v.id === "M15.SELECT@1"),
            )
            .map((v) => [v.id, conditionName(v)]),
        ].filter(([id]) => id !== old && (!shared || id === shared.recipe)),
      ];
      const sel = optionsFor(opts, "");
      sel.dataset.amend = uid;
      sel.onchange = () => {
        delete patch[uid];
        delete impact[uid];
        if (sel.value === "withdraw") impact[uid] = old;
        else if (sel.value) patch[uid] = sel.value;
      };
      label.append(sel);
      grid.append(label);
    }
    function submit(cancel) {
      if (!why.value.trim()) throw Error("변경 사유를 적어 주세요.");
      if (Object.keys(cancel ? patch : impact).length)
        throw Error("조건 변경과 철회는 별도로 요청하세요.");
      if (!Object.keys(cancel ? impact : patch).length)
        throw Error("변경할 Wafer를 지정하세요.");
      return cancel
        ? change(
            "REQUEST_CANCEL",
            e,
            { jobs: [k], impact: { [k]: impact } },
            false,
            why.value.trim(),
          )
        : change(
            "REVISE",
            e,
            { affected: [k], patch: { [k]: patch }, reason: why.value.trim() },
            false,
            why.value.trim(),
          );
    }
    action("조건 변경 요청", "REVISE", () => submit(false));
    action("선택 Wafer 철회 요청", "REQUEST_CANCEL", () => submit(true));
  }
  step.onchange = populate;
  populate();
}

let studyReport = null,
  studyRequest = 0;
function resetStudy() {
  studyRequest++;
  studyReport = null;
  $("studyBody").hidden = true;
  $("studyMessage").textContent = "";
  for (const k of [
    "studyGroups",
    "studyPlots",
    "studyMaps",
    "studyWafers",
    "studyCorr",
    "studyPath",
    "studyRef",
    "studyExp",
    "studyUid",
    "studyX",
  ])
    $(k).replaceChildren();
}
for (const id of [
  "studyStep",
  "studyMetric",
  "studyControl",
  "filterLot",
  "filterUid",
  "asof",
  "resultExp",
])
  $(id).addEventListener("input", resetStudy);
function studyArgs() {
  return new URLSearchParams(
    "step=" +
      $("studyStep").value +
      "&metric=" +
      $("studyMetric").value +
      ($("studyControl").checked ? "&control=include" : "") +
      filter(),
  );
}
$("studyLoad").onclick = async () => {
  resetStudy();
  const key = studyRequest,
    args = studyArgs();
  const r = await query("study?" + args);
  if (key !== studyRequest || args.toString() !== studyArgs().toString())
    return;
  if (!r.groups.length) {
    $("studyMessage").textContent =
      "선택 공정을 거쳐 M23까지 공개된 Wafer가 없습니다. 공정과 조회 범위를 확인하세요.";
    return;
  }
  studyReport = r;
  const choicesByRecipe = r.groups.map((g) => [
    g.recipe,
    master.variants[g.recipe]
      ? conditionName(master.variants[g.recipe])
      : "POR · " + g.recipe,
  ]);
  choices("studyRef", choicesByRecipe);
  choices("studyExp", choicesByRecipe);
  $("studyExp").selectedIndex = r.groups.length > 1 ? 1 : 0;
  choices(
    "studyX",
    r.correlations.map((c) => [
      c.metric,
      c.step + " · " + c.metric + " (" + c.unit + ")",
    ]),
  );
  choices(
    "studyUid",
    r.wafers.map((w) => [w.uid]),
  );
  $("studyMessage").textContent =
    r.run +
    " · " +
    r.model +
    " · " +
    r.as_of +
    " ms · " +
    r.wafers.length +
    "장 · " +
    r.groups.length +
    "개 조건" +
    (r.settings.focus_um != null
      ? " · 초점 " +
        r.settings.focus_um +
        " µm / 주입 " +
        r.settings.energy_pct +
        "% / 산화 " +
        r.settings.oxidation_C +
        " ℃ · " +
        r.settings.oxidation_s +
        " s / CMP " +
        r.settings.pressure_pct +
        "%"
      : "") +
    (r.confounds.length
      ? " · 함께 달라진 공정 " + r.confounds.join(", ")
      : "") +
    (r.groups.length === 1 ? " · 비교군이 없어 단일 조건만 표시합니다." : "") +
    (r.groups[0].recipe !== r.por
      ? " · 기본 POR가 없어 첫 조건을 기준으로 선택했습니다."
      : "");
  table(
    "studyCorr",
    r.correlations.map((c) => ({
      공정: c.step,
      계측: c.metric,
      단위: c.unit,
      Wafer: c.n,
      Pearson: statNumber(c.r),
    })),
    ["공정", "계측", "단위", "Wafer", "Pearson"],
  );
  const fields = [
    "lot",
    "uid",
    "role",
    "recipe",
    "experiments",
    "yield_pct",
    "vth_V",
    "ion_uA",
    "ss_mVdec",
    "ig_pA",
    "ioff_pA",
    ...r.correlations.map((c) => c.metric),
    "other",
  ];
  table(
    "studyWafers",
    r.wafers.map((w) =>
      Object.fromEntries(
        fields.map((k) => [
          k,
          typeof w[k] === "number" ? statNumber(w[k]) : w[k],
        ]),
      ),
    ),
    fields,
  );
  $("studyBody").hidden = false;
  drawComparison();
  showStudyPath();
};
function showStudyPath() {
  const uid = $("studyUid").value,
    r = studyReport;
  const list = values(state.jobs)
    .filter((j) => j.completed[uid] != null && j.completed[uid] <= r.as_of)
    .sort((a, b) => a.completed[uid] - b.completed[uid]);
  const row = r.wafers.find((w) => w.uid === uid);
  table(
    "studyPath",
    list.map((j) => ({
      공정: j.step,
      작업: master.steps[j.step].action_ko,
      장비: j.tool,
      Recipe: j.recipe,
      설정: JSON.stringify(j.params),
      EPS: j.lot_eps?.[uid]?.join(", ") || j.eps,
      관측: r.correlations
        .filter((c) => c.step === j.step && row[c.metric] != null)
        .map((c) => c.metric + " " + statNumber(row[c.metric]) + " " + c.unit)
        .join(" / "),
      완료시각: j.completed[uid],
    })),
    ["공정", "작업", "장비", "Recipe", "설정", "EPS", "관측", "완료시각"],
  );
}
$("studyUid").onchange = showStudyPath;
function studyCanvas(host, title) {
  const pane = node("div", ""),
    canvas = node("canvas", "");
  canvas.width = 720;
  canvas.height = 540;
  canvas.setAttribute("aria-label", title);
  pane.append(node("h3", title), canvas);
  $(host).append(pane);
  const ctx = canvas.getContext("2d");
  ctx.scale(2, 2);
  ctx.font = "12px system-ui";
  ctx.fillStyle = "#304659";
  return ctx;
}
function paintStudyMap(title, grid, vals, lo, hi) {
  const ctx = studyCanvas("studyMaps", title);
  if (lo == null || !vals.some(Number.isFinite)) {
    ctx.fillText("유효한 좌표 없음", 95, 130);
    return;
  }
  const cells = [];
  grid.forEach(([x, y], i) => {
    const v = vals[i],
      f = hi === lo ? 0.5 : (v - lo) / (hi - lo);
    ctx.fillStyle =
      v == null
        ? "#d2dce2"
        : f < 0.5
          ? "hsl(205,70%," + (36 + 112 * f) + "%)"
          : "hsl(14,78%," + (92 - 98 * (f - 0.5)) + "%)";
    const left = 176 + x * 8,
      top = 116 - y * 8;
    ctx.fillRect(left, top, 7.6, 7.6);
    cells.push({ left, top, x, y, v });
  });
  ctx.fillStyle = "#146395";
  ctx.fillText("하한 " + statNumber(lo), 15, 257);
  ctx.fillStyle = "#b13d21";
  ctx.fillText("상한 " + statNumber(hi), 224, 257);
  ctx.canvas.onmousemove = (evt) => {
    const rect = ctx.canvas.getBoundingClientRect(),
      x = ((evt.clientX - rect.left) * 360) / rect.width,
      y = ((evt.clientY - rect.top) * 270) / rect.height;
    const p = cells.find(
      (c) => x >= c.left && x < c.left + 8 && y >= c.top && y < c.top + 8,
    );
    ctx.canvas.title = p
      ? "Die (" + p.x + ", " + p.y + ") · " + statNumber(p.v)
      : "";
  };
}
function drawComparison() {
  const r = studyReport,
    ref = $("studyRef").value,
    exp = $("studyExp").value;
  const a = r.groups.find((g) => g.recipe === ref),
    b = r.groups.find((g) => g.recipe === exp);
  const diff = (v, w) => (v == null || w == null ? null : v - w);
  const metric = $("studyMetric").selectedOptions[0].text;
  const separate = a !== b;
  $("studyDelta").textContent = !separate
    ? "단일 조건 · " + metric
    : "EXP − REF · " +
      metric +
      " " +
      statNumber(diff(b.stats.mean, a.stats.mean)) +
      " · 수율 차이 " +
      statNumber(diff(b.yield_pct, a.yield_pct)) +
      " %p";
  table(
    "studyGroups",
    r.groups.map((g) => ({
      Recipe: g.recipe,
      Wafer: g.wafers,
      유효Die: g.valid,
      "수율 %": statNumber(g.yield_pct),
      평균: statNumber(g.stats.mean),
      "Δ REF": statNumber(diff(g.stats.mean, a.stats.mean)),
      표준편차: statNumber(g.stats.sd),
      최솟값: statNumber(g.stats.min),
      최댓값: statNumber(g.stats.max),
      한계미만: g.censored,
      불량사유: JSON.stringify(g.reasons),
    })),
    [
      "Recipe",
      "Wafer",
      "유효Die",
      "수율 %",
      "평균",
      "Δ REF",
      "표준편차",
      "최솟값",
      "최댓값",
      "한계미만",
      "불량사유",
    ],
  );
  $("studyMaps").replaceChildren();
  $("studyPlots").replaceChildren();
  const base = r.maps[ref],
    test = r.maps[exp],
    delta = test.map((v, i) => diff(v, base[i]));
  const vals = [...base, ...test].filter(Number.isFinite),
    lo = vals.length ? Math.min(...vals) : null,
    hi = vals.length ? Math.max(...vals) : null;
  paintStudyMap("REF · " + metric, r.grid, base, lo, hi);
  if (separate) {
    paintStudyMap("EXP · " + metric, r.grid, test, lo, hi);
    const z = Math.max(0, ...delta.filter(Number.isFinite).map(Math.abs));
    paintStudyMap("차이 · EXP − REF", r.grid, delta, -z, z);
  }
  const series = separate ? [a, b] : [a],
    colors = ["#146395", "#ce572e"];
  const ctx = studyCanvas(
    "studyPlots",
    "Wafer 분포 · 최소 / Q1 / 중앙 / Q3 / 최대",
  );
  const bounds = series
    .flatMap((g) => [g.stats.min, g.stats.max])
    .filter(Number.isFinite);
  if (bounds.length) {
    const min = Math.min(...bounds),
      max = Math.max(...bounds),
      scale = (x) => (min === max ? 190 : 64 + ((x - min) * 269) / (max - min));
    series.forEach(({ stats: s }, i) => {
      if (!s.n) return;
      const y = 58 + i * 107;
      ctx.fillStyle = ctx.strokeStyle = colors[i];
      ctx.lineWidth = 2;
      ctx.fillText((i ? "EXP" : "REF") + "  n=" + s.n, 12, y - 25);
      ctx.beginPath();
      ctx.moveTo(scale(s.min), y);
      ctx.lineTo(scale(s.max), y);
      ctx.stroke();
      ctx.fillStyle = i ? "#ffd5be" : "#cfecff";
      ctx.fillRect(scale(s.q1), y - 15, scale(s.q3) - scale(s.q1), 30);
      ctx.strokeRect(scale(s.q1), y - 15, scale(s.q3) - scale(s.q1), 30);
      ctx.fillStyle = colors[i];
      for (const v of [s.min, s.median, s.max])
        ctx.fillRect(scale(v) - 1, y - 16, 2, 32);
      ctx.fillText(
        [s.min, s.q1, s.median, s.q3, s.max].map(statNumber).join("  /  "),
        12,
        y + 39,
      );
    });
  } else ctx.fillText("유효 표본 없음", 95, 130);
  const h = studyCanvas("studyPlots", "Die 히스토그램 · 조건별 범위");
  series.forEach((g, i) => {
    const bins = g.histogram;
    if (!bins.length) return;
    const bottom = 105 + 129 * i,
      peak = Math.max(...bins.map((t) => t.n));
    h.fillStyle = colors[i];
    h.fillText(
      (i ? "EXP" : "REF") + " · 최대 " + peak + " Die",
      12,
      bottom - 85,
    );
    bins.forEach((t, j) => {
      const w = 310 / bins.length,
        height = (t.n / peak) * 73;
      h.fillRect(20 + j * w, bottom - height, w - 2, height);
    });
    h.fillText(
      statNumber(bins[0].lo) +
        "  ~  " +
        statNumber(bins.at(-1).hi) +
        "  " +
        metric,
      15,
      bottom + 17,
    );
  });
  const x = $("studyX").value,
    pairs = r.wafers.filter((w) => w[x] != null && w[r.metric] != null);
  const p = studyCanvas(
    "studyPlots",
    "산점도 · " + (x || "계측") + " → " + metric,
  );
  if (pairs.length) {
    const xs = pairs.map((w) => w[x]),
      ys = pairs.map((w) => w[r.metric]);
    const left = Math.min(...xs),
      right = Math.max(...xs),
      top = Math.max(...ys),
      bottom = Math.min(...ys);
    p.fillText(statNumber(top), 4, 18);
    p.fillText(statNumber(bottom), 4, 225);
    p.fillText(statNumber(left), 55, 247);
    p.fillText(statNumber(right), 280, 247);
    p.strokeStyle = "#afbfcb";
    p.strokeRect(54, 23, 284, 195);
    pairs.forEach((w) => {
      p.fillStyle =
        w.recipe === ref ? colors[0] : w.recipe === exp ? colors[1] : "#8297a4";
      p.beginPath();
      p.arc(
        left === right ? 196 : 54 + (284 * (w[x] - left)) / (right - left),
        top === bottom
          ? 120
          : 23 + (195 * (top - w[r.metric])) / (top - bottom),
        4,
        0,
        2 * Math.PI,
      );
      p.fill();
    });
  } else p.fillText("공통 수치 없음", 95, 130);
}
for (const id of ["studyRef", "studyExp", "studyX"])
  $(id).onchange = drawComparison;
for (const fmt of ["xlsx", "csv"]) {
  $(fmt === "xlsx" ? "studyXlsx" : "studyCsv").onclick = async () => {
    const r = studyReport,
      args = new URLSearchParams(r.filters);
    args.set("as_of", r.as_of);
    args.set("ref", $("studyRef").value);
    const blob = await query("study." + fmt + "?" + args);
    if (r !== studyReport) return;
    const a = node("a", "");
    a.download = r.run + "-" + r.step + "-" + r.as_of + "." + fmt;
    a.href = URL.createObjectURL(blob);
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  };
}
