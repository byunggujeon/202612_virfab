"use strict";
const rmsUI = (() => {
  let current,
    schemas,
    currentStep,
    selectedDoc,
    pinned,
    offset,
    plan,
    generation = 0;
  const button = (parent, label, fn, id) => {
    const el = node("button", label);
    if (id) el.id = id;
    el.onclick = async () => {
      el.disabled = true;
      try {
        await fn();
      } catch (e) {
        problem(e);
      } finally {
        el.disabled = false;
      }
    };
    $(parent).append(el);
    return el;
  };
  const activeRun = () => !!(state?.rms || (user.research_scope && run));
  const context = () =>
    activeRun() ? { run, scope: state.rms?.scope || user.research_scope } : {};
  const search = (path, q = {}) =>
    api(path + "?" + new URLSearchParams({ ...context(), ...q }));
  const step = () => $("rmStep").value;
  function filterSteps() {
    choices(
      "rmStep",
      schemas
        .filter(
          (s) => !$("rmType").value || s.process_type === $("rmType").value,
        )
        .map((s) => [s.step_id, s.step_id + " · " + s.display_name]),
    );
  }
  async function open(force = false) {
    const key = JSON.stringify([
      run,
      state?.rms?.rev,
      state?.catalog_rev,
      user.actor,
    ]);
    if (!force && key === current) return;
    if (current !== key) pinned = null;
    current = key;
    const list = await search("recipe-schemas");
    if (current !== key) return;
    schemas = list.items;
    $("rmContext").textContent =
      "NMOS_01 · PARAMETRIC@1 · " +
      schemas[0].recipe_schema_version +
      " · " +
      (context().scope || "SHARED") +
      " · " +
      (activeRun()
        ? run + " / 가용 목록 " + (state.rms?.rev || state.catalog_rev)
        : "공통 관리 전용 · 활성화하려면 PARAMETRIC@1 운전을 선택하세요.");
    $("rmTrials").hidden = !!user.research_scope || !activeRun();
    $("rmStudy").hidden = !activeRun();
    for (const op of ["APPROVE", "ISSUE", "RELEASE_LOT", "ADVANCE"])
      $("rm" + op).hidden = !can(op);
    choices("rmType", [
      ["", "전체"],
      ...[...new Set(schemas.map((s) => s.process_type))].map((x) => [x]),
    ]);
    const first = !step();
    filterSteps();
    if (first) $("rmStep").value = "M15.05";
    await find();
  }
  async function find(start = 0, choose = null) {
    invalidate();
    const ticket = ++generation;
    offset = start;
    currentStep = schemas.find((s) => s.step_id === step());
    if (
      pinned?.step_id !== step() ||
      pinned.master_rev !== currentStep.master_rev
    )
      pinned = null;
    const q = { step: step(), q: $("rmSearch").value, after: start, limit: 12 };
    if ($("rmKind").value) q.category = $("rmKind").value;
    if ($("rmState").value) q.status = $("rmState").value;
    const result = await search("recipes", q);
    if (ticket !== generation) return;
    $("rmPrev").disabled = !start;
    $("rmNext").disabled = result.next_cursor == null;
    $("rmList").replaceChildren();
    for (const item of result.items) {
      const label = item.category === "POR" ? "POR" : item.name;
      const b = button(
        "rmList",
        label +
          " · " +
          item.id +
          "\n" +
          item.status +
          (item.available
            ? " · 활성"
            : item.status === "RELEASED"
              ? " · 미활성"
              : ""),
        () => detail(item.id),
      );
      b.dataset.id = item.id;
    }
    if (!result.items.length) $("rmList").textContent = "조회 결과가 없습니다.";
    const selectable = result.items.filter((r) =>
      ["RELEASED", "RETIRED"].includes(r.status),
    );
    const options = new Map([
      [currentStep.por_recipe_id, "POR"],
      ...selectable.map((r) => [r.id, r.name]),
      ...(pinned ? [[pinned.id, pinned.name]] : []),
    ]);
    choices("rmCompare", [...options]);
    $("rmCompare").value = pinned?.id || currentStep.por_recipe_id;
    const id = choose || result.items[0]?.id;
    $("rmDetails").hidden = !id;
    if (id) await detail(id);
    invalidate();
    if (activeRun()) {
      const active = [
        currentStep.por_recipe_id,
        ...values(master.variants)
          .filter((v) => v.step === step())
          .map((v) => v.id),
      ];
      choices(
        "rmLevels",
        active.map((k) => [k]),
      );
      $("rmPreview").disabled = active.length < 2;
    }
  }
  async function detail(id) {
    const ticket = generation;
    const r = await search("recipes/" + id);
    if (ticket !== generation || r.step_id !== step()) return;
    selectedDoc = r;
    for (const b of $("rmList").children)
      b.setAttribute("aria-current", String(b.dataset.id === id));
    $("rmTitle").textContent = r.name + " · " + r.id;
    $("rmMeta").textContent = [
      r.category,
      r.status,
      r.author,
      currentStep.supported_tools.join(", "),
      r.base ? "복제 원본 " + r.base : "기준 관리",
      r.available ? "현재 운전 활성" : "",
    ]
      .filter(Boolean)
      .join(" · ");
    $("rmHistory").textContent = JSON.stringify(r, null, 2);
    $("rmNote").textContent = r.match
      ? "동일 조건이 있습니다. " + r.match
      : r.status === "RELEASED"
        ? "설정 유효성 등록 완료 · 실험 승인과 EPS 발행은 별도입니다."
        : "";
    $("rmLimits").textContent =
      currentStep.combination_constraints.join(" / ") ||
      currentStep.unavailable_reason ||
      "";
    const draft = ["DRAFT", "VALIDATED"].includes(r.status);
    const edit =
      can("CREATE_RECIPE_DRAFT") &&
      currentStep.dynamic_recipe_enabled &&
      (draft || r.status === "RELEASED");
    $("rmName").value = draft ? r.name : r.name.slice(0, 65) + " 복제";
    $("rmName").disabled = !edit;
    const actions = $("rmActions");
    actions.replaceChildren();
    const add = (label, op, extra) =>
      button(
        "rmActions",
        label,
        () => save(op, extra),
        "rm" + op + (extra?.revise ? "Rev" : ""),
      );
    if (edit && draft) {
      add("변경 저장", "UPDATE_RECIPE_DRAFT");
      add("초안 검증", "VALIDATE_RECIPE_DRAFT");
      if (r.status === "VALIDATED" && !r.match) {
        if (r.policy === "EQ_REVIEW")
          add("EQ 검토 요청", "SUBMIT_RECIPE_REVIEW");
        else add("불변 개정 등록", "RELEASE_RECIPE");
      }
    } else if (edit) {
      add("복제하여 초안 생성", "CREATE_RECIPE_DRAFT");
      if (r.category === "EXPERIMENTAL")
        add("후속 개정 초안", "CREATE_RECIPE_DRAFT", { revise: true });
    }
    if (
      r.status === "IN_REVIEW" &&
      user.roles.includes("EQ") &&
      r.author !== user.actor
    )
      add("검토 승인 및 등록", "RELEASE_RECIPE");
    if (r.category === "EXPERIMENTAL" && r.status === "RELEASED") {
      if (!r.enabled && activeRun() && can("ENABLE_RECIPE"))
        button(
          "rmActions",
          "현재 운전에 활성화",
          async () => {
            await send(
              "ENABLE_RECIPE",
              { id: run, rev: state.rms?.rev || state.catalog_rev },
              { recipe: r.id },
            );
            await reload(r.id);
          },
          "rmEnable",
        );
      if (
        can("RETIRE_RECIPE") &&
        (r.author === user.actor || user.roles.includes("EQ"))
      )
        button(
          "rmActions",
          "신규 사용 중지",
          async () => {
            if (
              confirm(
                r.id +
                  " 개정의 신규 사용을 중지하시겠습니까? 기존 발행 이력은 유지됩니다.",
              )
            )
              await save("RETIRE_RECIPE");
          },
          "rmRetire",
        );
    }
    const grid = node("table", ""),
      header = grid.createTHead().insertRow();
    for (const text of [
      "제어값",
      "단위",
      "허용 범위 / 간격",
      "POR",
      "비교",
      "선택 · 편집",
    ])
      header.append(node("th", text));
    const body = grid.createTBody();
    for (const def of values(currentStep.parameter_defs)) {
      const k = def.key,
        d = def.domain,
        line = body.insertRow();
      if (r.diff[k] !== undefined) line.className = "changed";
      for (const val of [
        def.label + " · " + k,
        def.unit || "—",
        d.values?.join("/") || d.min + " ~ " + d.max + " / " + d.resolution,
        def.por_value,
        pinned?.effective_parameters[k] ?? def.por_value,
      ])
        line.insertCell().textContent = val;
      const el = node(d.values ? "select" : "input", "");
      if (d.values) for (const v of d.values) el.add(new Option(v, v));
      else
        Object.assign(el, {
          type: "number",
          min: d.min,
          max: d.max,
          step: d.resolution,
          required: true,
        });
      el.dataset.key = k;
      el.setAttribute("aria-label", k);
      el.value = r.effective_parameters[k];
      el.disabled = !edit;
      line.insertCell().append(el);
    }
    $("rmInputs").replaceChildren(grid);
    const dirty = () => {
      for (const id of [
        "rmVALIDATE_RECIPE_DRAFT",
        "rmRELEASE_RECIPE",
        "rmSUBMIT_RECIPE_REVIEW",
      ])
        if ($(id)) $(id).disabled = true;
    };
    $("rmInputs").oninput = $("rmName").oninput = dirty;
  }
  async function save(op, extra = {}) {
    const r = selectedDoc;
    const create = op === "CREATE_RECIPE_DRAFT";
    let args = { scope: context().scope };
    if (create || op === "UPDATE_RECIPE_DRAFT") {
      const overrides = {};
      for (const e of $("rmInputs").querySelectorAll("[data-key]")) {
        if (!e.reportValidity()) return;
        overrides[e.dataset.key] =
          e.type === "number" ? e.valueAsNumber : e.value;
      }
      Object.assign(args, { overrides, name: $("rmName").value });
      if (create)
        Object.assign(args, context(), { base: r.id, step: step() }, extra);
    } else if (["RELEASE_RECIPE", "SUBMIT_RECIPE_REVIEW"].includes(op))
      args.content_hash = r.content_hash;
    const reply = await api("recipe-commands", {
      op,
      id: crypto.randomUUID(),
      target: create ? "D-" + crypto.randomUUID() : r.id,
      expected_rev: create ? 0 : r.rev,
      reason: $("rmReason").value,
      args,
    });
    $("rmKind").value = $("rmState").value = $("rmSearch").value = "";
    if (op === "RETIRE_RECIPE") await reload(r.id);
    else await find(0, reply.recipe.id);
  }
  async function reload(id) {
    master = await query("masters");
    if (user.research_scope) state = await query("");
    else {
      resetTrialPanel();
      current = null;
      await refresh();
    }
    if (user.research_scope) await open(true);
    if (id) await detail(id);
  }
  function invalidate() {
    plan = null;
    $("rmApply").disabled = true;
    $("rmReport").replaceChildren();
  }
  async function preview() {
    invalidate();
    const levels = [...$("rmLevels").selectedOptions].map((o) => o.value);
    if (levels.length < 2 || levels.length > 6) {
      $("rmNote").textContent = "서로 다른 개정 2~6개를 선택하세요.";
      return;
    }
    const repeats = +$("rmRep").value,
      qty = levels.length * repeats;
    const result = await api("runs/" + run + "/doe", {
      lot: { qty, profile: "FULL", prior: false },
      factors: { [step()]: levels },
      seed: 101,
      repeats,
      start: 1,
      shuffle: true,
    });
    plan = result;
    table("rmReport", result.assignments, ["slot", "block", "recipes"]);
    $("rmApply").disabled = !can("APPLY_LOT");
  }
  const renderReport = (rows) =>
    table("rmReport", rows, Object.keys(rows[0] || {}));
  async function submit() {
    const lot = $("rmLot").value;
    const rows = plan.rows.map((row) => ({
      ...row,
      target: row.target.map((uid) => lot + "-" + uid),
    }));
    await send(
      "APPLY_LOT",
      { id: $("rmExp").value, rev: 0 },
      {
        lot,
        slot_rev: 0,
        title: $("rmExp").value,
        objective: "등록 조건 비교",
        create: {
          qty: plan.assignments.length,
          carrier: "C-" + lot,
          plan_rev: "FULL",
        },
        rows,
      },
    );
    await reload();
  }
  async function operate(op) {
    const s = await query(""),
      ex = s.experiments[$("rmExp").value],
      lot = s.lots[$("rmLot").value];
    if (op === "APPROVE")
      await send(op, ex, { decision: "APPROVE", content_hash: ex.hash });
    if (op === "ISSUE")
      await send(op, ex, {
        approval_ids: [ex.hash],
        expected_revs: ex.lot_revs,
      });
    if (op === "RELEASE_LOT")
      await send(op, lot, { plan_rev: lot.plan_rev, ready_ms: s.ms });
    if (op === "ADVANCE") {
      state = s;
      await send(op, s, { until: s.ms + 400000000 }, true);
    }
    await reload();
  }
  async function restricted() {
    for (const id of ["newRun", "manageHistory", "rate", "play", "step"])
      $(id).hidden = true;
    for (const item of nav) item.hidden = item.id !== "rmsNav";
    $("workspace").hidden = false;
    $("runs").onchange = $("refresh").onclick = restricted;
    run = $("runs").value;
    state = run ? await query("") : null;
    master = run ? await query("masters") : null;
    $("time").textContent = run ? state.ms + " ms" : "연구용 운전이 없습니다.";
    current = null;
    page(8);
    if (!state) await open(true);
  }
  $("rmTrials").onclick = () => page(2);
  $("rmType").onchange = () => {
    filterSteps();
    return find();
  };
  for (const id of ["rmStep", "rmState", "rmKind"])
    $(id).onchange = () => find();
  $("rmFind").onclick = () => find();
  $("rmPrev").onclick = () => find(offset - 12);
  $("rmNext").onclick = () => find(offset + 12);
  $("rmPin").onclick = () => {
    pinned = selectedDoc;
    return find(offset, selectedDoc.id);
  };
  $("rmCompare").onchange = async () => {
    pinned = await search("recipes/" + $("rmCompare").value);
    await detail(selectedDoc.id);
  };
  $("rmLevels").onchange = $("rmRep").oninput = invalidate;
  $("rmPreview").onclick = preview;
  $("rmApply").onclick = submit;
  for (const [label, op] of [
    ["실험 승인", "APPROVE"],
    ["EPS 발행", "ISSUE"],
    ["Lot 투입", "RELEASE_LOT"],
    ["시간 진행", "ADVANCE"],
  ])
    button("rmOps", label, () => operate(op), "rm" + op);
  button(
    "rmOps",
    "실행 이력",
    async () =>
      renderReport((await query("trace?step=" + step() + "&limit=1000")).items),
    "rmTrace",
  );
  button(
    "rmOps",
    "조건별 수율",
    async () =>
      renderReport(
        (await query("yield?group_by=recipe&source_step=" + step())).items,
      ),
    "rmYield",
  );
  button(
    "rmOps",
    "Wafer별 특성",
    async () => renderReport((await query("m23-summary")).wafers),
    "rmWafers",
  );
  return { open, restricted };
})();
