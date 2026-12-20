"use strict";
const edits = [];
const revisionForm = $("revision");
const baseProfiles = [...$("profile").options].map((o) => [o.value, o.text]);
function loadDesign() {
  edits.length = 0;
  editList();
  const profiles = [
    ...baseProfiles,
    ...Object.entries(master.flows)
      .filter(([id]) => !baseProfiles.some(([k]) => k === id))
      .map(([id, steps]) => [id, id + " · " + steps[0] + " → " + steps.at(-1)]),
  ];
  for (const id of ["profile", "scope"]) {
    choices(id, profiles);
    $(id).value =
      profiles.find(([k]) =>
        master.flows[k].every((s) => master.steps[s].choices),
      )?.[0] || "M23";
  }
  $("profile").onchange();
  const rails = Object.entries(master.rails).map(([k, z]) => [
    k,
    k + " · " + z,
  ]);
  for (const id of ["rail", "railFrom"]) choices(id, rails);
  const steps = values(master.steps).map((v) => [
    v.step,
    v.step + " · " + v.action_ko,
  ]);
  for (const id of ["firstStep", "lastStep", "sourceStep"]) choices(id, steps);
  $("sourceStep").value = "M23.01";
  choices(
    "existing",
    [...Object.keys(master.tools), ...master.stockers.map((s) => s.id)].map(
      (k) => [k],
    ),
  );
  revisionFields();
}
function showRoute() {
  const path = master.flows[$("profile").value],
    missing = path.filter((k) => !master.steps[k].choices);
  $("routeSummary").textContent =
    path[0] +
    " → " +
    path.at(-1) +
    " · " +
    path.length +
    "방문 · " +
    (missing.length
      ? "장비 미등록 " + missing.length + "건 · " + missing[0]
      : $("profile").value === "FULL"
        ? "직접 투입"
        : "투입 전 선행 상태 계산");
  $("lotForm").querySelector("button").disabled =
    !!missing.length || !can("CREATE_LOT");
  table(
    "routeTable",
    path.map((k) => {
      const v = master.steps[k];
      return {
        방문: k,
        공정: v.action_ko,
        장비: v.choices || "미등록 · " + v.group,
        Recipe: v.recipe,
        조건: v.gate,
      };
    }),
    ["방문", "공정", "장비", "Recipe", "조건"],
  );
}
function revisionFields() {
  const kind = $("kind").value;
  const labels = {
    template: ["CELL", "RECIPE", "TOOL"],
    qualified: ["TOOL", "CELL"],
    unit: ["RECIPE"],
    value: ["RECIPE"],
    first: ["FLOW"],
    last: ["FLOW"],
    existing: ["MOVE", "REMOVE"],
    port: ["MOVE", "TOOL", "STOCKER"],
    rail: ["MOVE", "TOOL", "STOCKER", "LINK"],
    railFrom: ["LINK"],
    link: ["LINK"],
    slots: ["STOCKER"],
    key: ["CELL", "RECIPE", "TOOL", "STOCKER", "FLOW"],
  };
  for (const [name, kinds] of Object.entries(labels)) {
    const label = $(name + "Label");
    label.hidden = !kinds.includes(kind);
    label.querySelector("input,select").disabled = label.hidden;
  }
  choices(
    "template",
    kind === "RECIPE"
      ? values(master.variants).map((v) => [
          v.id,
          v.step + " · " + conditionName(v),
        ])
      : kind === "CELL"
        ? values(master.tools)
            .filter((t) => t.group === "ETEST" && !t.exclusion)
            .map((t) => [t.id])
        : values(master.templates).map((t) => [
            t.id,
            t.id + " · " + t.name + " · " + t.access,
          ]),
  );
  updateLocation();
}
function updateLocation() {
  const kind = $("kind").value;
  const key = kind === "MOVE" ? $("existing").value : $("template").value;
  const source = kind === "MOVE" ? master.coordinates[key] : null;
  if (source) {
    $("rail").value = master.links[key][0][0];
    revisionForm.elements.y.value = source[1];
  } else if (kind === "TOOL") {
    const t = master.templates[key];
    $("rail").value = (t.port_y == 18 ? "N" : "S") + Math.floor(+t.port_x / 5);
    revisionForm.elements.y.value = +t.port_y + (+t.port_y === 18 ? -4 : 4);
  } else if (kind === "STOCKER") revisionForm.elements.y.value = 26;
  designHint();
}
function designHint() {
  const kind = $("kind").value;
  let hint = "자격을 등록한 장비만 공정에 배정됩니다.";
  $("scopeEditor").hidden = kind !== "FLOW";
  if (kind === "FLOW") {
    const steps = Object.keys(master.steps).filter(
      (k) => k >= $("firstStep").value && k <= $("lastStep").value,
    );
    editScope(steps);
    hint =
      steps.length +
      "방문 · 미등록 장비 " +
      steps.filter((k) => !master.steps[k].choices).length +
      "건 · 세정에서 열처리까지, 출고에서 시험까지는 함께 편성하세요.";
  } else if (kind === "RECIPE") {
    const v = master.variants[$("template").value],
      key = v.override.split("=")[0];
    hint =
      "ID에 @개정을 포함하세요. " +
      key +
      " · " +
      (master.limits[key]?.join(
        ["enum", "ratio"].includes(v.unit) ? " 또는 " : " ~ ",
      ) ?? v.options.join(" 또는 ")) +
      " " +
      v.unit +
      " · 공정당 최대 5개입니다. 새 개정은 같은 값 또는 마지막 추천 조건을 대체합니다.";
  } else if (kind === "EMPTY")
    hint =
      "장비와 Stocker를 모두 제외합니다. 기본 선로와 공정 정의는 유지됩니다.";
  else if (kind === "LINK")
    hint =
      "같은 구역의 인접한 두 지점만 연결할 수 있습니다. 장비 위치와 생산 구역 경계는 유지됩니다.";
  else if (kind === "REMOVE")
    hint = "마지막 적격 장비를 제거하면 해당 공정의 입고가 제한됩니다.";
  else if (kind !== "CELL") {
    const anchor = $("rail").value;
    hint =
      anchor +
      " · " +
      master.rails[anchor] +
      " · X " +
      master.coordinates[anchor][0] +
      " m · Y " +
      (anchor.startsWith("N") ? "1~21 또는 23~26" : "26~29 또는 31~51") +
      " m · " +
      hint;
  }
  $("designHint").textContent = hint;
}
$("kind").onchange = revisionFields;
$("template").onchange = $("existing").onchange = updateLocation;
for (const id of ["rail", "firstStep", "lastStep"]) $(id).onchange = designHint;
function editRow() {
  const d = Object.fromEntries(new FormData(revisionForm)),
    kind = $("kind").value;
  const id = d.key?.trim(),
    template = $("template").value,
    qualified = !!d.qualified;
  const position = { node: $("rail").value, y: +d.y };
  switch (kind) {
    case "EMPTY":
      return { kind, id: "Blank" };
    case "REMOVE":
      return { kind, id: $("existing").value };
    case "MOVE":
      return { kind, id: $("existing").value, ...position };
    case "LINK":
      return {
        kind,
        id: $("railFrom").value,
        node: $("rail").value,
        enabled: $("linkMode").value === "open",
      };
    case "TOOL":
      return { kind, id, template, qualified, ...position };
    case "STOCKER":
      return { kind, id, ...position, slots: +d.slots };
    case "FLOW":
      return {
        kind,
        id,
        first: $("firstStep").value,
        last: $("lastStep").value,
        ...(masterVisits ? { visits: masterVisits.read().flow } : {}),
      };
    case "RECIPE":
      return {
        kind,
        id,
        template,
        unit: d.unit.trim(),
        ...(d.value.trim() ? { value: d.value.trim() } : {}),
      };
    case "CELL":
      return {
        kind,
        id,
        template,
        qualified,
        analyzer: id + "-SPA",
        card: id + "-CARD",
      };
  }
}
function editList() {
  $("edits").replaceChildren();
  $("saveEdits").disabled = !edits.length;
  for (const [i, row] of edits.entries()) {
    const item = node("li", JSON.stringify(row) + " "),
      del = node("button", "제외");
    del.onclick = () => {
      edits.splice(i, 1);
      editList();
    };
    item.append(del);
    $("edits").append(item);
  }
  revisionForm.querySelector("button").textContent = edits.length
    ? "현재 항목과 목록 검증"
    : "초안 검증";
}
$("addEdit").onclick = () => {
  if (!revisionForm.reportValidity()) return;
  edits.push(editRow());
  editList();
};
async function saveDesign(rows) {
  if (!revisionForm.elements.name.reportValidity()) return;
  const current = run;
  await change(
    "EDIT_MASTER",
    { id: revisionForm.elements.name.value.trim(), rev: 0 },
    { base_rev: state.master_rev, change_set: rows },
  );
  if (run === current) {
    edits.length = 0;
    editList();
  }
}
$("saveEdits").onclick = () => saveDesign([...edits]);
revisionForm.onsubmit = (event) => {
  event.preventDefault();
  return saveDesign([...edits, editRow()]);
};
function drawDesign() {
  const svg = $("designMap"),
    ys = values(master.coordinates).map((c) => c[1]);
  const low = Math.min(18, ...ys),
    height = (Math.max(34, ...ys) - low) * 16 + 80;
  svg.setAttribute("viewBox", "0 0 1728 " + height);
  svg.replaceChildren();
  const point = (k) => [
    36 + (master.coordinates[k][0] - 2.5) * 14.4,
    40 + (master.coordinates[k][1] - low) * 16,
  ];
  function add(tag, attrs, parent = svg) {
    const obj = document.createElementNS(svg.namespaceURI, tag);
    for (const [key, value] of Object.entries(attrs))
      obj.setAttribute(key, value);
    parent.append(obj);
    return obj;
  }
  for (const [k, links] of Object.entries(master.links)) {
    const [x1, y1] = point(k);
    for (const [end, , policy] of links) {
      if (policy === "EMPTY" || (policy === "BOTH" && k > end)) continue;
      const [x2, y2] = point(end);
      add("line", {
        x1,
        y1,
        x2,
        y2,
        stroke: policy === "BOTH" ? "#9cb5c1" : "#d37626",
        "stroke-width": 3,
      });
    }
  }
  const colors = { FE: "#205975", BE: "#087869", TEST: "#59478e" };
  for (const [key, [x, y]] of Object.entries(master.coordinates)) {
    const [px, py] = point(key),
      station = state.stations[key],
      zone = station?.zone || master.rails[key];
    const info =
      key +
      " · " +
      zone +
      " · (" +
      x +
      ", " +
      y +
      ") m" +
      (station ? " · 잔여 " + station.free + "/" + station.capacity : "");
    const g = add("g", {
      transform: "translate(" + px + " " + py + ")",
      role: "button",
      tabindex: 0,
      "aria-label": info,
    });
    add("title", {}, g).textContent = info;
    const w = station ? 69 : 40;
    add(
      "rect",
      {
        x: -w / 2,
        y: -12,
        width: w,
        height: 24,
        rx: station ? 4 : 12,
        fill: station ? colors[zone] : "#eef4f7",
        stroke: colors[zone],
      },
      g,
    );
    add(
      "text",
      { y: 4, "text-anchor": "middle", fill: station ? "white" : colors[zone] },
      g,
    ).textContent = key.length > 9 ? key.slice(0, 8) + "…" : key;
    g.onclick = () => {
      $("mapInfo").textContent = info;
      if (station) {
        if (!["MOVE", "REMOVE"].includes($("kind").value))
          $("kind").value = "MOVE";
        $("existing").value = key;
        revisionFields();
      } else {
        $("rail").value = key;
        designHint();
      }
    };
    g.onkeydown = (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        g.onclick();
      }
    };
  }
  $("mapInfo").textContent =
    "FE 전공정 · BE 금속 공정 · TEST 시험실 · 주황색 선은 구역 경계입니다.";
}
