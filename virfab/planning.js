"use strict";

// The same editor serves published scopes and experiments. Only an experiment can pause a job.
function editVisits(container, baseline, initial, canStop) {
  let rows;
  const panel = $(container);
  const header = node("div", ""),
    summary = node("strong", ""),
    box = node("div", "");
  header.className = "row";
  box.className = "visitList scroll";
  const reset = node("button", "기준 복원");
  reset.type = "button";
  reset.onclick = () => load({ flow: baseline, stops: [] });
  header.append(summary, reset);
  panel.replaceChildren(
    header,
    node(
      "small",
      "연속된 계측 구간에서 방문을 추가하거나 순서를 조정할 수 있습니다. 일부 계측과 재편 방문은 생략할 수 있습니다. 추가 세정은 시간과 장비 점유에만 반영합니다. 시간은 24장 기준 예산 합계이며 반송과 대기를 제외합니다.",
    ),
    box,
  );
  function load(plan) {
    rows = plan.flow.map((step, i) => ({ step, stop: plan.stops.includes(i) }));
    render();
  }
  const inspection = (key) => master.inspections.includes(key);
  function render() {
    const elapsed = (steps) =>
      steps.reduce((total, k) => total + Number(master.steps[k].cohort_min), 0);
    const before = elapsed(baseline),
      after = elapsed(rows.map((r) => r.step));
    const stops = rows.filter((r) => r.stop).length;
    summary.textContent =
      baseline.length +
      " → " +
      rows.length +
      "방문 · " +
      before.toFixed(1) +
      " → " +
      after.toFixed(1) +
      "분" +
      (canStop ? " · 중단 " + stops + "곳" : "");
    const grid = node("table", ""),
      head = grid.createTHead().insertRow();
    for (const title of [
      "순번",
      "기준",
      "실행안",
      "공정",
      "적격 장비",
      "기본 Recipe",
      "편집",
      ...(canStop ? ["완료 후"] : []),
    ])
      head.append(node("th", title));
    const body = grid.createTBody();
    for (let i = 0; i < Math.max(rows.length, baseline.length); i++) {
      const item = rows[i],
        key = item?.step,
        v = master.steps[key],
        line = body.insertRow();
      if (key !== baseline[i]) line.className = "modified";
      if (key) line.dataset.step = key;
      for (const value of [
        i + 1,
        baseline[i],
        key,
        v?.action_ko,
        v?.choices,
        v?.recipe,
      ])
        line.insertCell().textContent = value || "—";
      const controls = line.insertCell();
      if (!item) continue;
      function action(label, disabled, fn) {
        const b = node("button", label);
        b.disabled = disabled;
        b.type = "button";
        b.setAttribute("aria-label", key + " " + label);
        b.onclick = () => {
          fn();
          rows.at(-1).stop = false;
          render();
        };
        controls.append(b);
      }
      if (
        inspection(key) ||
        master.washes.includes(key) ||
        master.optional.includes(key)
      ) {
        const count = rows.filter((r) => r.step === key).length;
        action(
          "↑",
          !inspection(key) || !inspection(rows[i - 1]?.step),
          () => ([rows[i - 1], rows[i]] = [item, rows[i - 1]]),
        );
        action(
          "↓",
          !inspection(key) || !inspection(rows[i + 1]?.step),
          () => ([rows[i + 1], rows[i]] = [item, rows[i + 1]]),
        );
        action(
          "추가",
          count >= 4 || !(inspection(key) || master.washes.includes(key)),
          () => rows.splice(i + 1, 0, { step: key, stop: false }),
        );
        action(
          "삭제",
          rows.length === 1 || (!master.optional.includes(key) && count === 1),
          () => rows.splice(i, 1),
        );
      } else controls.textContent = "순서 고정";
      if (canStop) {
        const cell = line.insertCell();
        if (i < rows.length - 1 && !master.locked.includes(key)) {
          const label = node("label", "중단"),
            check = node("input", "");
          check.type = "checkbox";
          check.checked = item.stop;
          check.setAttribute("aria-label", key + " 완료 후 중단");
          check.onchange = () => {
            item.stop = check.checked;
            render();
          };
          label.prepend(check);
          cell.append(label);
        }
      }
    }
    box.replaceChildren(grid);
  }
  load(initial);
  return {
    load,
    read: () => ({
      flow: rows.map((r) => r.step),
      stops: rows.flatMap((r, i) => (r.stop ? [i] : [])),
    }),
  };
}

let masterVisits, planVisits, planContext;
function editScope(steps) {
  $("scopeEditor").hidden = false;
  masterVisits = steps.length
    ? editVisits("scopeVisits", steps, { flow: steps, stops: [] }, false)
    : null;
  if (!masterVisits)
    $("scopeVisits").textContent =
      "종료 방문은 시작 방문과 같거나 뒤에 있어야 합니다.";
}
function storedPlan(e) {
  return { flow: e.flow || master.flows[e.scope], stops: e.stops || [] };
}
function loadPlan(e) {
  const key = JSON.stringify([run, e.id, e.plan_rev]);
  if (planContext === key) return;
  planContext = key;
  $("waferGroups").dataset.edited = "";
  planVisits = editVisits(
    "planVisits",
    master.flows[e.scope],
    storedPlan(e),
    true,
  );
  $("variant").value = values(e.patch)[0] || "";
  $("criteria").value = e.criteria || "전체 대상 측정";
  $("planEditor").open = !!e.flow;
}
function savedGroups(e) {
  return e.rows.filter((r) => r.destination);
}
function storedGroups() {
  return [...$("waferGroups").children].flatMap((el) =>
    el.hidden ? [] : el.readGroups(),
  );
}
function groupField(parent, label, control) {
  const field = node("label", label + " ");
  field.append(control);
  parent.append(field);
  return control;
}
function optionsFor(list, initial) {
  const el = node("select", "");
  for (const [value, text] of list) el.add(new Option(text ?? value, value));
  if (initial !== undefined) el.value = initial;
  return el;
}
function waferPanel(lot, box, saved, steps) {
  const host = node("div", ""),
    head = node("div", ""),
    content = node("div", "");
  host.className = "waferPanel";
  head.className = "row";
  const modes = [
    ["1", "전체 Lot"],
    ["2", "2그룹"],
  ];
  if (lot.qty > 2) modes.push(["3", "3그룹"]);
  const mode = groupField(
    head,
    lot.id + " · Wafer 편성",
    optionsFor(modes, String(saved.length || 1)),
  );
  mode.className = "groupCount";
  const status = node("strong", "");
  head.append(status);
  host.append(head, content);
  host.hidden = !box.checked;
  box.onchange = () => {
    if (+mode.value > 1) $("waferGroups").dataset.edited = "yes";
    host.hidden = !box.checked;
  };
  const p2 = !!lot.snapshot?.prior;
  const controlled = [box.gas, box.arm, ...(box.conditions || [])].filter(
    Boolean,
  );
  const fields = [
    ...new Set(
      values(master.variants)
        .map((v) => v.step)
        .filter((k) => steps.includes(k)),
    ),
  ].sort();
  const defaultGroup = (i) => ["REF", "EXP", "EXP"][i];
  const uidGrid = node("div", "");
  uidGrid.className = "uidGrid";
  function show(prior) {
    const n = +mode.value;
    for (const field of controlled) field.disabled = n > 1;
    content.replaceChildren();
    status.textContent = "";
    host.readGroups = () => [];
    if (n === 1) return;
    const explain = node(
      "p",
      "발행 시 Sorter에서 그룹별로 새 Lot과 FOUP을 만들고 원래 Slot 번호를 유지합니다. 그룹 조건이 공통 Plan보다 우선하며 비어 있는 그룹은 저장할 수 없습니다.",
    );
    content.append(explain);
    const cards = node("div", "");
    cards.className = "groupCards";
    const groups = Array.from({ length: n }, (_, i) => {
      const old = prior[i],
        tag = String.fromCharCode(65 + i);
      const card = node("div", ""),
        badge = node("strong", "그룹 " + tag);
      cards.append(card);
      card.append(badge);
      function input(label, value) {
        const field = groupField(card, label, node("input", ""));
        field.value = value;
        field.maxLength = 96;
        return field;
      }
      const arm = groupField(
        card,
        "실험군",
        optionsFor(
          [["REF"], ["EXP"], ["SPARE", "예비 · 미발행"]],
          old?.group_id || defaultGroup(i),
        ),
      );
      const id = input("Lot ID", old?.destination.id || lot.id + "-" + tag);
      const carrier = input(
        "FOUP",
        old?.destination.carrier || lot.carrier + "-" + tag,
      );
      const stage = groupField(
        card,
        "장비 제한 방문",
        optionsFor(
          [
            ["", "공통 최종 장비"],
            ...[...new Set(steps)].map((k) => [
              k,
              k + " " + master.steps[k].action_ko,
            ]),
          ],
          old?.step || "",
        ),
      );
      const tool = groupField(card, "허용 장비", node("select", ""));
      function chooseTools() {
        tool.replaceChildren(new Option("전체 적격 장비", ""));
        if (stage.value)
          for (const t of master.steps[stage.value].choices.split("|"))
            tool.add(new Option(t, t));
        tool.disabled = !stage.value || arm.value === "SPARE";
      }
      stage.onchange = chooseTools;
      chooseTools();
      if (old?.tools?.length === 1) tool.value = old.tools[0];
      const conditions = {};
      if (!p2)
        for (const step of fields) {
          const v = master.steps[step],
            opts = [
              ["", "공통 Plan"],
              [v.recipe, "기본 POR"],
              ...values(master.variants)
                .filter((x) => x.step === step)
                .map((x) => [x.id, conditionName(x)]),
            ];
          conditions[step] = groupField(
            card,
            step + " " + v.action_ko,
            optionsFor(opts, old?.conditions?.[step] || ""),
          );
          conditions[step].dataset.step = step;
        }
      arm.onchange = () => {
        for (const sel of [stage, ...values(conditions)])
          sel.disabled = arm.value === "SPARE";
        tool.disabled = !stage.value || arm.value === "SPARE";
      };
      arm.onchange();
      return { badge, arm, id, carrier, tag, conditions, stage, tool };
    });
    uidGrid.replaceChildren();
    const selectors = lot.uids.map((uid, index) => {
      const assigned = prior.findIndex((row) => row.target.includes(uid));
      const sel = optionsFor(
        groups.map(({ tag }, i) => [String(i), tag]),
        String(assigned >= 0 && assigned < n ? assigned : index % n),
      );
      sel.dataset.uid = uid;
      sel.onchange = counts;
      groupField(uidGrid, "#" + lot.slot_map[uid] + " " + uid, sel);
      return sel;
    });
    function counts() {
      const totals = groups.map(
        (g, i) => selectors.filter((s) => +s.value === i).length,
      );
      status.textContent =
        totals.join(" / ") +
        "장" +
        (totals.includes(0) ? " · 빈 그룹을 채워 주세요." : "");
      groups.forEach(
        (g, i) =>
          (g.badge.textContent = "그룹 " + g.tag + " · " + totals[i] + "장"),
      );
    }
    counts();
    const buttons = node("div", "");
    buttons.className = "row";
    for (const [label, rule] of [
      ["교차 배정", (i) => i % n],
      ["Slot 순 배정", (i) => Math.floor((i * n) / lot.qty)],
    ]) {
      const b = node("button", label);
      b.onclick = () => {
        $("waferGroups").dataset.edited = "yes";
        selectors.forEach((s, i) => (s.value = String(rule(i))));
        counts();
      };
      buttons.append(b);
    }
    content.append(buttons, uidGrid, cards);
    host.readGroups = () =>
      groups.map((g, i) => {
        const target = lot.uids.filter((_, j) => +selectors[j].value === i);
        const conditions = Object.fromEntries(
          Object.entries(g.conditions)
            .filter(([, el]) => el.value)
            .map(([step, el]) => [step, el.value]),
        );
        return {
          lot: lot.id,
          target,
          group_id: g.arm.value,
          destination: {
            id: g.id.value.trim(),
            carrier: g.carrier.value.trim(),
          },
          ...(g.arm.value === "SPARE"
            ? { spare: true }
            : {
                ...(g.stage.value
                  ? {
                      step: g.stage.value,
                      tools: g.tool.value
                        ? [g.tool.value]
                        : master.steps[g.stage.value].choices.split("|"),
                    }
                  : {}),
                ...(Object.keys(conditions).length ? { conditions } : {}),
              }),
        };
      });
  }
  mode.onchange = () => show(host.readGroups());
  show(saved);
  return host;
}
function renderGroups(steps, saved) {
  const host = $("waferGroups");
  host.replaceChildren();
  for (const box of $("targets").querySelectorAll("input")) {
    const lot = state.lots[box.value];
    if (lot.qty >= 2)
      host.append(
        waferPanel(
          lot,
          box,
          saved.filter((r) => r.lot === lot.id),
          steps,
        ),
      );
  }
}
function groupedRows(rows, tools, step) {
  const parts = storedGroups();
  return rows.flatMap((row) => {
    const groups = parts.filter((r) => r.lot === row.lot);
    if (!groups.length) return [row];
    if (
      groups.some(
        (g) => !g.target.length || !g.destination.id || !g.destination.carrier,
      )
    )
      throw Error("모든 그룹에 Wafer와 Lot ID, FOUP을 지정하세요.");
    if (groups.every((g) => g.spare))
      throw Error("한 그룹 이상을 실험에 배정하세요.");
    return groups.map((g) => ({ tools, step, ...g }));
  });
}
$("waferGroups").oninput = () => {
  $("waferGroups").dataset.edited = "yes";
};
