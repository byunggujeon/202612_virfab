"use strict";
const $ = (id) => document.getElementById(id);
const pages = [...document.querySelectorAll("article section")];
const nav = [...document.querySelectorAll("nav button")].sort(
  (a, b) => +a.dataset.page - +b.dataset.page,
);
let user,
  master,
  run,
  state,
  tab = 0,
  cursor = 0,
  records = [],
  selected = 0,
  pending = false;
let token = sessionStorage.getItem("fabToken");
const can = (op) => user.ops.includes(op);
const values = (object) => Object.values(object);
function conditionName(v, detailed = false) {
  if (v.effective_parameters) {
    const name = v.legacy_ids?.join(", ") || (v.label !== v.id ? v.label : "");
    return [name, v.alternative ? "제어값 대안" : "", v.override, v.id]
      .filter(Boolean).join(" · ");
  }
  const value = v.override.split("=")[1];
  const unit = v.unit === "enum" ? "" : " " + v.unit;
  const text =
    v.label + " " + (detailed ? v.nominal + " → " : "") + value + unit;
  return text + " · " + v.effect + " · " + v.id;
}
function node(tag, text) {
  const element = document.createElement(tag);
  element.textContent = text;
  return element;
}
function choices(id, options) {
  const el = $(id),
    previous = el.value;
  el.replaceChildren(
    ...options.map(([key, label]) => new Option(label ?? key, key)),
  );
  if (options.some(([key]) => key === previous)) el.value = previous;
}
function table(id, rows, fields, scope = "") {
  const block = $(id);
  if (!rows.length) {
    block.textContent = "표시할 항목이 없습니다.";
    return;
  }
  const grid = node("table", ""),
    header = grid.createTHead().insertRow();
  for (const key of fields) header.append(node("th", key));
  const body = grid.createTBody();
  for (const item of rows) {
    const line = body.insertRow();
    for (const key of fields) {
      const value = item[key];
      line.insertCell().textContent =
        typeof value === "object" && value !== null
          ? JSON.stringify(value)
          : (value ?? "—");
    }
  }
  // Keep the scroll container mounted across clock ticks, even while dragging.
  const context = JSON.stringify([run, scope]);
  const box = block.firstElementChild;
  if (box?.dataset.tableContext === context) {
    box.replaceChildren(grid);
  } else {
    const wrapper = node("div", "");
    wrapper.className = "scroll";
    wrapper.dataset.tableContext = context;
    wrapper.append(grid);
    block.replaceChildren(wrapper);
  }
}
function action(id, op, fn, enabled = true) {
  const button = $(id);
  button.disabled = !can(op) || !enabled;
  button.title = !can(op)
    ? op + " 권한 필요"
    : enabled
      ? ""
      : "현재 상태에서 실행할 수 없습니다.";
  button.onclick = fn;
}
async function api(path, body) {
  const res = await fetch("/api/" + path, {
    headers: {
      Authorization: "Bearer " + token,
      "Content-Type": "application/json",
    },
    method: body ? "POST" : "GET",
    body: body ? JSON.stringify(body) : undefined,
    keepalive:
      !!body &&
      path.endsWith("/notebook") &&
      new Blob([JSON.stringify(body)]).size < 60000,
  });
  if (
    res.ok &&
    (path === "compare.xlsx" ||
      path.includes("/yield-insights.xlsx?") ||
      path.endsWith("/yield-experiment.xlsx") ||
      path.includes("export.csv") ||
      path.includes("/m23-summary.xlsx?") ||
      /inline[.](csv|xlsx)$/.test(path) ||
      /\/study\.(csv|xlsx)\?/.test(path))
  )
    return res.blob();
  const data = await res.json();
  if (!res.ok && path === "history/delete") {
    const messages = {
      HISTORY_CHANGED:
        "다른 작업으로 이력이 변경됐습니다. 창을 닫고 다시 선택하세요.",
      LOT_BUSY: "예약, 반송 또는 처리 중인 Lot은 개별 삭제할 수 없습니다.",
      SHARED_LINEAGE: "재편으로 연결된 모든 Lot을 함께 선택하세요.",
      RUN_ACTIVE: "자동 운전 중입니다. 정지 후 다시 선택하세요.",
      SHARED_EXPERIMENT: "같은 실험에 연결된 모든 Lot을 선택하세요.",
      FORBIDDEN: "관리자 권한이 필요합니다.",
    };
    throw Error(messages[data.code] || data.code);
  }
  if (data.code === "BAD_UNIT") {
    const field = $("revision").elements.unit;
    field.focus();
    throw Error("BAD_UNIT · 복제 기준과 같은 단위를 입력하세요.");
  }
  if (!res.ok && data.code === "STALE")
    throw Object.assign(
      Error("개정이 변경됐습니다. 최신 정보를 확인하세요."),
      data,
    );
  if (res.ok) return data;
  const designErrors = {
    THICKNESS_REQUIRED:"대상 전 장의 최근 잔존 두께가 938 nm 이상인지 확인하세요.",
    REMEASURE_REQUIRED:"실패한 모든 UID의 재측정이 필요합니다.",
    REWORK_LIMIT:"허용된 재작업 횟수 또는 대상 범위를 확인하세요.",
    PM_LIMIT: "장비별 허용 범위 안에서 정비 주기를 입력하세요.",
    PM_DURATION: "정비 시간은 1~1,440분 사이 정수입니다.",
    DUPLICATE_SOURCE: "같은 운전과 Lot은 한 번만 선택하세요.",
    DOE_CAPACITY:
      "배정에 " +
      data.need +
      "장이 필요합니다. 시작 Slot부터 " +
      data.available +
      "장을 사용할 수 있습니다.",
    DOE_LEVELS: "인자별로 서로 다른 Recipe를 2개 이상 선택하세요.",
    DRAFT_CHANGED:
      "다른 탭에서 초안이 변경됐습니다. 저장본을 확인한 뒤 복구하세요.",
    WIP_CONFLICT:
      "다른 예약 또는 배정과 충돌합니다. Lot과 공동 참여 신청을 확인하세요.",
    CONDITION_CONFLICT: [
      data.experiment,
      data.step,
      data.uid,
      "기존 신청과 Recipe가 다릅니다.",
    ].join(" · "),
    STARTED:
      "이미 시작한 작업은 변경할 수 없습니다. 진행 상태를 새로고침하세요.",
    SORT_CONFLICT:
      "재편 대기나 자동 분할을 선택한 Lot은 분할 후 대상 Lot을 선택하세요.",
    TRIAL_APPROVAL: "Lot 실험을 발행하거나 철회하세요.",
    P2_REQUIRED: "P2에서는 M15.05의 기본 조건과 SELECT만 선택할 수 있습니다.",
    INVALID_PORT: "연결 지점의 Y 범위를 확인하세요.",
    PORT_CONFLICT: "이 위치에는 이미 장비가 있습니다.",
    ZONE: "장비의 공정 구역과 선로 구역이 다릅니다.",
    INVALID_LINK: "같은 구역의 인접 지점과 현재 연결 상태를 확인하세요.",
    DISCONNECTED: "선로가 끊겨 차량이 도달할 수 없는 구간이 생깁니다.",
    CONDITION_LIMIT:
      "이 공정에는 이미 실험 조건이 5개 있습니다. 사용자 정의 조건을 정리하세요.",
    BAD_VALUE: "변경값과 단위를 확인하세요.",
    INVALID_FLOW:
      (data.index != null
        ? data.index +
          1 +
          "번 방문 · 기준 " +
          (data.expected || "종료") +
          " · 입력 " +
          (data.actual || "없음") +
          " · "
        : "") + "공정 순서와 조건, 필수 검사를 확인하세요.",
    INVALID_STOP:
      "마지막 방문, 세정 중이거나 인계 중인 지점에는 중단을 지정할 수 없습니다.",
    SORTER_REQUIRED: "해당 구역의 사용 가능한 Sorter가 필요합니다.",
    CONSERVATION:
      "각 Wafer를 한 그룹에만 배정하고 빈 그룹이 없는지 확인하세요.",
    SLOT: "중복된 Lot ID·FOUP 또는 Slot 정보를 확인하세요.",
    MISSING_TOOL:
      "필요한 장비가 없습니다. " +
      (Array.isArray(data.steps) ? data.steps : []).join(", "),
  };
  if (designErrors[data.code])
    throw Error(data.code + " · " + designErrors[data.code]);
  throw Error(
    data.code +
      (data.current_rev
        ? " · 현재 개정 " + data.current_rev + " · 새로고침 후 검토"
        : ""),
  );
}
function problem(error) {
  $("notice").dataset.kind = "error";
  $("notice").textContent = error.message;
}
window.addEventListener("unhandledrejection", (e) => problem(e.reason));
const query = (path) => api("runs/" + encodeURIComponent(run) + "/" + path);
const formData = (event) => Object.fromEntries(new FormData(event.target));
async function send(op, obj, args = {}, clock = false, reason) {
  const cmd = {
    id: crypto.randomUUID(),
    op,
    target: obj.id,
    expected_rev: obj.rev,
    reason: reason || "운영 화면 · " + op,
    args,
  };
  if (clock) cmd.epoch = state.epoch;
  const result = await api(
    op === "CREATE_RUN" ? "runs" : "runs/" + run + "/commands",
    cmd,
  );
  $("notice").dataset.kind = "ok";
  const label = {
    CREATE_RUN: "운전 생성",
    CREATE_LOT: "Lot 입고",
    APPLY_LOT: "Lot 실험 신청",
    SUBMIT: "신청",
    AUTO_ALLOCATE: "자동 배정",
    APPROVE: "승인",
    ISSUE: "발행",
    PRIORITY: "우선순위·납기 변경",
    PLAY: "재생",
    PAUSE: "정지",
    STEP: "한 시점 진행",
    RELEASE_LOT: "Lot 투입",
    REVISE: "개정 요청",
    REQUEST_CANCEL: "철회 요청",
    CONFIRM_CANCEL: "철회 확정",
  }[op];
  $("notice").textContent =
    (label ? label + " 완료 · " : "처리 완료 · ") +
    op +
    " · " +
    obj.id +
    " · rev " +
    result.new_rev +
    " · " +
    result.applied_ms +
    " ms";
}
async function change(...args) {
  const [op, obj] = args,
    source = run;
  try {
    await send(...args);
  } catch (error) {
    if (
      error.code === "STALE" &&
      source === run &&
      tab === 2 &&
      obj.status === "DRAFT" &&
      obj.id === $("exp").value &&
      ["EDIT_PLAN", "EDIT_SPLIT", "SUBMIT"].includes(op)
    )
      return reviewConflict(obj, readDraft());
    throw error;
  }
  if (source !== run) return;
  if (op === "EDIT_SPLIT") $("waferGroups").dataset.edited = "";
  if (tab === 2 && ["EDIT_PLAN", "EDIT_SPLIT", "SUBMIT"].includes(op))
    editorBase = null;
  await refresh();
}
function page(index) {
  if (tab !== index) window.scrollTo(0, 0);
  tab = index;
  pages.forEach((p, i) => {
    p.hidden = i !== tab;
    nav[i].classList.toggle("active", i === tab);
    if (i === tab) nav[i].setAttribute("aria-current", "page");
    else nav[i].removeAttribute("aria-current");
  });
  if (state) render();
  if (index === 6) refreshDesk();
}
nav.forEach((b, i) => (b.onclick = () => page(i)));
choices(
  "rate",
  [1, 10, 60, 100, 600, 1000, 3600, 7200, 10000, 0].map((n) => [
    String(n),
    n ? n + "×" : "MAX",
  ]),
);
$("rate").value = "0";
$("scope").innerHTML = $("profile").innerHTML;
$("login").onsubmit = async (event) => {
  event.preventDefault();
  token = $("token").value.trim();
  await connect();
};
$("logout").onclick = async () => {
  await finishNoteWrites();
  sessionStorage.removeItem("fabToken");
  location.reload();
};
async function connect(preferred) {
  user = await api("me");
  $("deskNav").hidden = !can("APPLY_LOT");
  sessionStorage.setItem("fabToken", token);
  $("identity").textContent = user.actor + " · " + user.roles.join(" / ");
  $("login").hidden = true;
  $("logout").hidden = false;
  document.querySelector("main").hidden = false;
  const runs = (await api("runs")).items;
  choices(
    "runs",
    runs.map((r) => [r.id]),
  );
  if (runs.some((r) => r.id === preferred)) $("runs").value = preferred;
  if (user.research_scope) return rmsUI.restricted();
  $("manageHistory").hidden = !user.roles.includes("ADMIN") || !runs.length;
  for (const id of ["runs", "rate", "play", "step", "refresh"])
    $(id).hidden = !runs.length;
  action("newRun", "CREATE_RUN", () => openRunForm());
  await chooseRun();
}

async function openRunForm(recipeMaster) {
  const { versions } = await api("masters");
  choices("version", [
    [user.master_rev, "NMOS5-MF@1"],
    ...versions.map((v) => [v.version, v.id]),
  ]);
  if (recipeMaster) {
    $("version").value = recipeMaster;
    $("responseChoice").value = "PARAMETRIC@1";
    $("modelSettings").hidden = true;
  }
  $("create").showModal();
}

let historyRuns = [];
const busyLot = (lot) =>
  [
    "RESERVED",
    "MOVING",
    "RUNNING",
    "INTERRUPTED",
    "SORTING",
    "RETURNING",
  ].includes(lot.state);
const currentHistory = () => historyRuns.find((item) => item.id === run);
const selectedHistory = () =>
  Array.from(
    $("historyList").querySelectorAll("input:checked"),
    (box) => box.value,
  );

function renderHistory() {
  const scope = $("historyScope").value;
  const partial = scope === "lots";
  const current = currentHistory();
  const items = partial ? current.lots : historyRuns;
  $("historyHelp").textContent = partial
    ? run +
      " · 선택한 Lot의 작업, 반송, 관측, 곡선과 연관 실험을 삭제합니다. 해당 Lot이 포함된 복구 지점과 저장 분석도 함께 삭제됩니다. 가상 시각과 장비 누적 사용량은 유지됩니다."
    : "운전과 그 안의 실험, Lot, 작업, 측정 결과, 복구 지점과 저장 분석을 함께 삭제합니다. 독립된 분기본은 따로 선택합니다. 계정과 Fab 기준 정보는 유지됩니다.";
  const list = $("historyList");
  list.replaceChildren();
  if (!items.length) list.textContent = "이 운전에 등록된 Lot이 없습니다.";
  for (const item of items) {
    const label = node("label", "");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.value = item.id;
    box.checked = scope === "all";
    box.disabled = partial
      ? current.status === "AUTO" || busyLot(item)
      : box.checked || item.status === "AUTO";
    const text = node("span", item.id);
    if (partial) {
      const linked = Object.keys(current.experiments).filter((key) =>
        current.experiments[key].includes(item.id),
      );
      text.append(
        node(
          "small",
          [
            item.state,
            item.qty + "장",
            "관측 " + item.observations + "건",
            ...linked.map((id) => "실험 " + id),
          ].join(" · "),
        ),
      );
    } else {
      text.append(
        node(
          "small",
          [
            item.status,
            "Lot " + item.lots.length + "개",
            "실험 " + Object.keys(item.experiments).length + "개",
          ].join(" · "),
        ),
      );
    }
    label.append(box, text);
    list.append(label);
  }
  updateImpact();
}

function updateImpact() {
  const scope = $("historyScope").value;
  const selected = new Set(selectedHistory());
  const partial = scope === "lots";
  const targets = partial
    ? [currentHistory()]
    : historyRuns.filter((r) => selected.has(r.id));
  const lots = targets
    .flatMap((r) => r.lots)
    .filter((lot) => !partial || selected.has(lot.id));
  let blocker = "";
  if (partial) {
    for (const [child, source] of Object.entries(currentHistory().snapshots)) {
      if (selected.has(source) && !selected.has(child))
        blocker =
          "선행 물성을 복제한 Lot도 선택하세요. " + source + " → " + child;
    }
    for (const group of currentHistory().families) {
      if (
        group.some((id) => selected.has(id)) &&
        !group.every((id) => selected.has(id))
      ) {
        blocker = "재편으로 연결된 Lot을 함께 선택하세요. " + group.join(", ");
        break;
      }
    }
    for (const [key, group] of Object.entries(currentHistory().experiments)) {
      if (
        group.some((id) => selected.has(id)) &&
        !group.every((id) => selected.has(id))
      ) {
        blocker =
          "실험 " +
          key +
          "에 연결된 Lot을 함께 선택하세요. " +
          group.join(", ");
        break;
      }
    }
  }
  if (targets.some((r) => r.status === "AUTO"))
    blocker = "자동 운전을 정지한 뒤 이 창을 다시 여세요.";
  const observations = lots.reduce((sum, lot) => sum + lot.observations, 0);
  $("impact").textContent =
    (partial ? "" : "운전 " + targets.length + "개 · ") +
    "Lot " +
    lots.length +
    "개 · 관측 " +
    observations.toLocaleString() +
    "건";
  $("historyError").textContent =
    blocker ||
    (partial && currentHistory().lots.some(busyLot)
      ? "예약·반송·처리 중인 Lot은 작업이 끝나면 선택할 수 있습니다."
      : "");
  $("deleteHistory").textContent =
    scope === "all" ? "전체 운전 삭제" : "선택 삭제";
  $("deleteHistory").disabled = !selected.size || !!blocker;
}

$("manageHistory").onclick = async () => {
  historyRuns = (await api("history")).items;
  if (!currentHistory()) return connect();
  $("historyScope").value = "lots";
  renderHistory();
  $("history").showModal();
};
$("historyScope").onchange = renderHistory;
$("historyList").onchange = updateImpact;
$("cancelHistory").onclick = () => $("history").close();
$("historyForm").onsubmit = async (event) => {
  event.preventDefault();
  if ($("deleteHistory").disabled) return;
  const scope = $("historyScope").value;
  const selected = selectedHistory();
  const targets =
    scope === "lots"
      ? [currentHistory()]
      : historyRuns.filter((r) => selected.includes(r.id));
  const label =
    scope === "lots"
      ? run + "의 Lot"
      : scope === "all"
        ? "전체 운전"
        : "선택 운전";
  if (
    !confirm(
      label +
        " " +
        selected.join(", ") +
        "\n" +
        $("impact").textContent +
        "\n삭제 후 되돌릴 수 없습니다. 삭제하시겠습니까?",
    )
  )
    return;
  const request = {
    scope,
    runs: Object.fromEntries(targets.map((r) => [r.id, r.version])),
    confirm: "DELETE",
  };
  if (scope === "lots") request.lots = selected;
  $("deleteHistory").disabled = true;
  try {
    const result = await api("history/delete", request);
    $("history").close();
    $("notice").dataset.kind = "ok";
    $("notice").textContent =
      label + " " + result.deleted + "개를 삭제했습니다.";
    await connect(run);
  } catch (error) {
    if ($("history").open) $("historyError").textContent = error.message;
    else problem(error);
  }
};
$("close").onclick = () => $("create").close();
$("runForm").onsubmit = async (event) => {
  event.preventDefault();
  const d = formData(event);
  try {
    await send(
      "CREATE_RUN",
      { id: d.name, rev: 0 },
      {
        seed: +d.seed,
        master_rev: $("version").value,
        mode: "DYNAMIC",
        policy: d.policy,
        ...(d.response === "PARAMETRIC@1" ? {response: d.response} : d.response
          ? {
              response: d.response,
              settings: Object.fromEntries(
                [...$("modelSettings").querySelectorAll("select")].map((el) => [
                  el.name,
                  +el.value,
                ]),
              ),
            }
          : {}),
      },
    );
    $("create").close();
    await connect(d.name);
  } catch (e) {
    $("create").close();
    problem(e);
  }
};
async function chooseRun() {
  await finishNoteWrites();
  resetDesk();
  resetTracking();
  inlineView.reset();
  electricalView.reset();
  $("dispatchPanel").close();
  $("fabPanel").close();
  $("yiPanel").close();
  $("inPanel").close();
  resetMonitoring();
  resetTrialPanel();
  resetWorkspaces();
  resetExperiments();
  resetStudy();
  run = $("runs").value;
  cursor = 0;
  state = null;
  records = [];
  selected = 0;
  editorBase = null;
  $("binFilter").value = "";
  $("filterLot").value = $("filterUid").value = "";
  $("trace").close();
  $("conflict").close();
  for (const id of ["exp", "lot", "sample", "variant", "restriction", "tool"])
    choices(id, []);
  for (const form of document.querySelectorAll("article form")) form.reset();
  $("gradeField").hidden = true;
  $("fullPacking").hidden = true;
  $("sortPanel").dataset.context = "";
  $("carRecord").value = "";
  choices("resultExp", []);
  $("asof").value = "";
  $("targets").replaceChildren();
  $("waferGroups").replaceChildren();
  planContext = null;
  $("workspace").hidden = true;
  if (!run) {
    master = null;
    $("time").textContent = "등록된 운전이 없습니다.";
    return;
  }
  const active = run;
  const resolved = await query("masters");
  if (active !== run) return;
  master = resolved;
  if (can("APPLY_LOT")) await loadNotes();
  if (active !== run) return;
  choices(
    "studyStep",
    Object.entries(master.steps).map(([k, v]) => [k, k + " · " + v.action_ko]),
  );
  $("studyStep").value = "M21.01";
  setupComparison();
  loadDesign();
  choices(
    "tool",
    Object.keys(master.tools).map((t) => [t]),
  );
  $("tool").onchange = admin;
  page(0);
  await refresh();
}
$("runs").onchange = chooseRun;
$("refresh").onclick = () => refresh();
async function refresh() {
  const active = run;
  const snap = await api("runs/" + encodeURIComponent(run));
  if (run !== active) return;
  if (snap.rms && state && (snap.rms.rev !== state.rms?.rev || snap.library_rev !== state.library_rev)) {
    master = await query("masters");
    if (snap.rms.rev !== state.rms?.rev) resetTrialPanel();
    else if (trialCurrent) $("trialWafers").dataset.rev = "";
  }
  state = snap;
  document.querySelector('[data-yi="lab"]').hidden = !!state.rms;
  if (state.rms) $("trialPrior").value = "";
  $("workspace").hidden = false;
  $("controls").dataset.status = state.status;
  const auto = state.status === "AUTO",
    paused = state.status === "PAUSED";
  const ms = state.ms;
  $("time").textContent =
    Math.floor(ms / 86400000) +
    "일 " +
    new Date(ms % 86400000).toISOString().slice(11, 23) +
    " · " +
    ms +
    " ms · " +
    state.status +
    (state.response ? " · " + state.response : "") +
    (auto ? " " + (state.rate || "MAX") + "×" : "");
  $("play").textContent = auto ? "정지" : "재생";
  action(
    "play",
    auto ? "PAUSE" : "PLAY",
    () =>
      change(
        auto ? "PAUSE" : "PLAY",
        state,
        auto ? {} : { rate: +$("rate").value },
        true,
      ),
    auto || paused,
  );
  action(
    "step",
    "STEP",
    () => change("STEP", state, {}, true),
    paused && state.next_ms !== null,
  );
  $("rate").onchange = () => {
    if (auto) return change("RATE", state, { rate: +$("rate").value }, true);
  };
  monitoringControls();
  await render();
  if ($("waferHistory").open) loadWafer();
  if ($("dispatchPanel").open) drawDispatch();
  intakeView.render();
}
setInterval(async () => {
  if (
    user?.research_scope || state?.status !== "AUTO" ||
    pending ||
    $("trace").open ||
    $("conflict").open
  )
    return;
  pending = true;
  try {
    await refresh();
  } catch (e) {
    problem(e);
  } finally {
    pending = false;
  }
}, 800);
function render() {
  return [
    overview,
    mes,
    eco,
    results,
    admin,
    showBoard,
    renderDesk,
    inlineView.render,
    () => rmsUI.open(),
  ][tab]();
}
function overview() {
  const lots = values(state.lots),
    assets = values(state.equipment);
  $("metrics").replaceChildren();
  productionOverview(lots, assets);
  for (const [name, value] of [
    [
      "재공 Wafer",
      lots
        .filter((l) => ["ACTIVE", "STORED"].includes(l.lifecycle))
        .reduce((a, l) => a + l.qty, 0),
    ],
    [
      "가동 장비",
      assets.filter((a) => a.status === "RUN").length + " / " + assets.length,
    ],
    ["보류 Lot", lots.filter((l) => l.holds.length).length],
    ["공개 Die", Object.values(state.results.bins).reduce((a, b) => a + b, 0)],
  ]) {
    const card = node("div", name);
    card.className = "card";
    card.append(node("b", value));
    $("metrics").append(card);
  }
  $("floor").replaceChildren();
  for (const key of Object.keys(master.tools).sort(
    (a, b) =>
      master.tools[a].port_y - master.tools[b].port_y ||
      master.tools[a].port_x - master.tools[b].port_x,
  )) {
    const a = state.equipment[key],
      btn = node("button", key);
    btn.dataset.state = a.status;
    const station = state.stations[key];
    btn.dataset.occupied = String(station.free < station.capacity);
    btn.append(
      node("small", a.status),
      node(
        "small",
        "Port " + (station.capacity - station.free) + "/" + station.capacity,
      ),
    );
    btn.title = master.tools[key].name;
    btn.onclick = () => {
      $("tool").value = key;
      page(4);
    };
    $("floor").append(btn);
  }
  dashboard(lots, assets);
}
function productionOverview(lots, assets) {
  const started = lots.filter((l) => !l.parents && l.lifecycle !== "CREATED");
  const total = started.reduce(
    (sum, l) => sum + Object.keys(l.entry_map || l.slot_map).length,
    0,
  );
  const closed = state.inventory.counts.CLOSED || 0;
  const roots = new Map(started.map((l) => [l.id, true]));
  for (const w of values(state.inventory.wafers)) {
    if (w.lifecycle !== "CLOSED" && roots.has(w.root_lot))
      roots.set(w.root_lot, false);
  }
  const complete = [...roots.values()].filter(Boolean).length;
  const split = values(state.sorts || {}).filter(
    (o) => o.automatic && o.status === "DONE",
  ).length;
  const pm = assets.reduce(
    (n, a) => n + (a.automatic_services?.length || 0),
    0,
  );
  $("throughput").textContent =
    "전기검사 완료 " +
    closed +
    " / " +
    total +
    "장 · 원본 Lot 전량 완료 " +
    complete +
    " / " +
    started.length +
    "개";
  $("closedProgress").max = total || 1;
  $("closedProgress").value = closed;
  $("flowCounts").textContent =
    "자동 분할 " +
    split +
    "회 · 자동 정비 시작 " +
    pm +
    "회 · Q 초과 " +
    lots.reduce((n, l) => n + Object.keys(l.overdue || {}).length, 0) +
    "장 · 모듈 종료 " +
    (state.inventory.counts.MODULE_DONE || 0) +
    "장";
  const flow = state.flow;
  const blocked = flow.status === "DEADLOCK";
  $("congestion").hidden = !flow.waits.length;
  $("congestion").dataset.blocked = String(blocked);
  $("flowWarning").textContent =
    (blocked ? "교착 · 해소할 예정 사건 없음" : "자원 대기") +
    " · " +
    flow.waits.length +
    " Lot";
  $("flowHint").textContent = blocked
    ? "점유 Lot의 보류, 고장, 보관 요청과 도착 Port를 확인하세요. MES에서 안전하게 취소 가능한 반송을 취소하거나 빈 Stocker로 옮긴 후 재생하세요."
    : "대기 중인 Lot과 목적지 점유 현황입니다. 자동 분할을 위해 후공정 Sorter에서 자식 FOUP용 Port 두 개를 확보합니다.";
  if (flow.waits.length)
    table(
      "flowRows",
      flow.waits.map((row) => ({
        Lot: row.lot,
        사유: waits[row.reason] || row.reason,
        대상: row.resources.join(", "),
        점유: row.owners.join(", ") || "—",
      })),
      ["Lot", "사유", "대상", "점유"],
    );
}
$("profile").onchange = () => {
  $("gradeField").hidden = $("profile").value !== "FULL";
  $("fullPacking").hidden = $("gradeField").hidden;
  showRoute();
};
$("lotForm").onsubmit = async (event) => {
  event.preventDefault();
  const d = formData(event),
    qty = +d.qty,
    profile = $("profile").value;
  const capacity =
    profile === "FULL"
      ? +$("inboundSize").value
      : master.flows[profile].includes("M20.01") &&
          qty > 21 &&
          confirm(
            "기본 경로에서 22장 이상은 Q 한도를 초과할 수 있습니다. 21장씩 나누어 입고할까요?",
          )
        ? 21
        : 25;
  for (let offset = 0; offset < qty; offset += capacity) {
    const suffix = qty > capacity ? "-" + (offset / capacity + 1) : "",
      id = d.name + suffix;
    const slots = Object.fromEntries(
      Array.from({ length: Math.min(capacity, qty - offset) }, (_, i) => [
        id + "-W" + String(i + 1).padStart(2, "0"),
        i + 1,
      ]),
    );
    await send(
      "CREATE_LOT",
      { id, rev: 0 },
      {
        product: "NMOS_01",
        qty: Object.keys(slots).length,
        plan_rev: profile,
        ...(profile === "FULL" ? { grade: d.grade.trim() || "STANDARD" } : {}),
        carrier: d.carrier + suffix,
        slot_map: slots,
      },
    );
  }
  await refresh();
  if (qty <= capacity) $("lot").value = d.name;
  mes();
};
$("lot").onchange = mes;
$("prior").onchange = mes;
$("snapshotFrom").onchange = mes;
const waits = {
  BE_CAPACITY: "후공정 여유 공간 확보 대기",
  Q_PRIORITY: "세정 후 검사 우선 처리 중",
  Q_PORT: "세정 전 검사·열처리 Port 대기",
  SORT_PORT: "분할용 Port 두 개 대기",
  PM_REQUIRED: "누적 처리량 한도 · 정비 필요",
  PM: "정비 시간과 중복",
  TOOL_DOWN: "장비 고장 · 수리 및 재자격 대기",
  QA_REVIEW: "재자격 완료 · QA의 작업 재개 승인 대기",
  EPS_REVIEW: "EPS 변경 검토 중",
  EPS_CANCELLED: "부분 취소 확정",
  SOURCE_PORT: "출발 Port 대기",
  PORT_FULL: "도착 Port 만석",
  DEST_FULL: "Stocker 빈칸 대기",
  OHT_WAIT: "가용 차량 또는 경로 대기",
  OHT_DOWN: "차량 복구 대기",
  STOCKED: "보관 중 · 공정 복귀 가능",
  UNIT_BUSY: "앞 Lot 가공 완료 대기",
  Q_PM: "예방 정비와 겹쳐 세정 대기 중",
  Q_WINDOW: "검사 장비 또는 열처리로 대기 중",
  Q_TRAFFIC: "반송 경로 대기 중",
  Q_SPLIT_REQUIRED: "120분 내 적재 불가 · 소량으로 나누어 입고하세요.",
  TRIAL_APPROVAL: "Lot 실험 승인·발행 대기",
  Q_REVIEW: "Q 초과 · 재세정 또는 처분 검토 필요",
  DUMMY_REQUIRED: "Dummy 자격 또는 사용 한도 확인 필요",
  EXIT_BLOCK: "출고 요건 확인 필요",
  FAB_OUT: "출고 승인 대기",
  RECEIPT: "시험실 스캔 대기",
  SCAN_MISMATCH: "인수 격리 · 실물 재대조 필요",
  SORT: "재편 대기",
  PR_CHECK: "식각 전 PR 검토",
  SORT_SCAN: "재편 스캔 중",
  UNIT_DOWN: "Chamber 수리 또는 자격 확인 대기",
};
function thermal(l) {
  const cycles = l.jobs
    .map((k) => state.jobs[k])
    .filter((j) => j.step === "M21.01");
  const job = cycles[0];
  $("thermal").hidden = !job;
  if (!job) return;
  const f = l.forecast;
  $("rewash").hidden = !l.overdue;
  if (l.overdue) {
    choices(
      "reviewUid",
      Object.keys(l.dry).map((uid) => [uid, uid+(l.overdue[uid]?" · 초과":" · 동시 세정")]),
    );
    action("review", "REVIEW_REWASH", () => {
      const evidence = $("reviewEvidence").value.trim();
      if (!evidence || !$("lower").value || !$("loss").value)
        return problem(Error("두께와 추가 손실, 검토 근거를 입력하세요."));
      return change("REVIEW_REWASH", l, {
        uid: $("reviewUid").value,
        lower_nm: +$("lower").value,
        loss_nm: +$("loss").value,
        evidence,
      });
    });
    table(
      "reviews",
      (l.reviews || []).map((r) => ({
        ...r,
        판정: r.decision === "BLOCK" ? "하한 미달 · 금지" : "별도 승인 필요",
      })),
      [
        "uid",
        "판정",
        "remaining_nm",
        "lower_nm",
        "loss_nm",
        "evidence",
        "actor",
        "ms",
      ],
      l.id,
    );
  }
  $("qStatus").textContent = [
    "건조 종료부터 첫 적재까지 최대 120분",
    f && "최대 예상 " + (f.max_q_ms / 60000).toFixed(2) + "분",
    l.q_lower_ms &&
      "반송 제외 최소 " + (l.q_lower_ms / 60000).toFixed(2) + "분",
    ...cycles.map(
      (j, i) =>
        i +
        1 +
        "회차 " +
        j.params.gas +
        " · " +
        j.params.temp_C +
        " ℃ · " +
        j.params.soak_min +
        "분",
    ),
    l.overdue && "초과 UID 보류 · 잔존 두께와 승인 근거 확인 전 재세정 금지",
  ]
    .filter(Boolean)
    .join(" · ");
  table(
    "qTimes",
    l.uids.map((uid) => {
      const cycle = cycles.find((j) => j.q_ms?.[uid] != null);
      const dry = cycle?.dry_ms?.[uid] ?? l.dry[uid];
      return {
        UID: uid,
        "FOUP Slot": l.slot_map[uid],
        "건조 종료 (ms)": dry,
        "마감 (ms)": dry == null ? null : dry + state.dispatch.q_limit_ms,
        "적재 (ms)": cycle?.start_ms,
        "실제 Q (ms)": cycle?.q_ms?.[uid],
        "남은 Q (ms)":
          dry == null || cycle
            ? null
            : dry + state.dispatch.q_limit_ms - state.ms,
        상태: l.overdue?.[uid]
          ? "초과"
          : cycle
            ? "적재 완료"
            : dry
              ? "대기"
              : "건조 전",
      };
    }),
    [
      "UID",
      "FOUP Slot",
      "건조 종료 (ms)",
      "마감 (ms)",
      "적재 (ms)",
      "실제 Q (ms)",
      "남은 Q (ms)",
      "상태",
    ],
    l.id,
  );
  $("boatPanel").hidden = !job.boat;
  if (job.boat)
    table(
      "boat",
      cycles.flatMap((c) =>
        (c.boat || []).map((b, i) =>
          typeof b === "string"
            ? { slot: i + 1, uid: b }
            : { ...b, 회차: c.cohort || 1, Recipe: c.recipe },
        ),
      ),
      ["회차", "Recipe", "slot", "uid", "home", "dummy", "rev", "use"],
      l.id,
    );
}

function shipping(l) {
  const t = l.transfer;
  $("shipping").hidden = !l.steps.includes("M22.01") || l.state === "CREATED";
  if ($("shipping").hidden) return;
  const approving = l.wait === "FAB_OUT" && !t && !l.holds.length;
  const scanning = ["AWAIT_SCAN", "QUARANTINE"].includes(t?.status);
  $("outForm").hidden = !approving;
  $("scanForm").hidden = !scanning;
  $("transferStatus").textContent = [
    l.handoff === "MANUAL" ? "작업자 인계" : "자동 인계",
    t?.approval && "승인 " + t.approval.actor + " · " + t.approval.evidence,
    l.fab_out_ms != null && "출고 " + l.fab_out_ms + " ms",
    l.received_ms != null && "인수 " + l.received_ms + " ms",
    (approving || scanning) && "확정 후 재생을 눌러 계속하세요.",
  ]
    .filter(Boolean)
    .join(" · ");
  const m = t?.manifest || l;
  table(
    "manifest",
    Object.entries(m.slot_map)
      .sort((a, b) => a[1] - b[1])
      .map(([uid, slot]) => ({
        FOUP: m.carrier,
        Slot: slot,
        UID: uid,
        "Slot 개정": t?.slot_rev ?? l.slot_rev,
        "문서 개정": t?.manifest_rev,
      })),
    ["FOUP", "Slot", "UID", "Slot 개정", "문서 개정"],
    l.id,
  );
  if (t?.attempts.length)
    table("attempts", t.attempts, ["ms", "actor", "scan", "diff"], l.id);
  else $("attempts").replaceChildren();
  if (approving) {
    $("manifestPanel").open = true;
    action("ship", "FAB_OUT", () => {
      const approval = $("evidence").value.trim();
      if (!approval) return problem(Error("출고 승인 근거를 입력하세요."));
      return change("FAB_OUT", l, {
        manifest: { carrier: l.carrier, slot_map: l.slot_map },
        slot_rev: l.slot_rev,
        approval,
      });
    });
  }
  if (scanning) {
    const diff = t.attempts.at(-1)?.diff;
    if (diff?.length)
      table(
        "scanDiff",
        diff.map((d) => ({ 항목: d.field, 승인: d.expected, 실물: d.actual })),
        ["항목", "승인", "실물"],
        l.id,
      );
    else $("scanDiff").replaceChildren();
    action("receive", "RECEIVE", async () => {
      const carrier = $("scanCarrier").value.trim();
      if (!carrier) return problem(Error("실물 FOUP을 입력하세요."));
      const slots = new Map();
      for (const line of $("scanSlots").value.split(/\r?\n/)) {
        if (!line.trim()) continue;
        const pair = line.split(",").map((v) => v.trim());
        const [slot, uid] = pair;
        if (
          pair.length !== 2 ||
          !uid ||
          slots.has(uid) ||
          !/^([1-9]|1[0-9]|2[0-5])$/.test(slot)
        )
          return problem(Error("Slot 번호 1~25와 고유 UID를 확인하세요."));
        slots.set(uid, +slot);
      }
      try {
        await change("RECEIVE", t, {
          manifest_rev: t.manifest_rev,
          scan: { carrier, slot_map: Object.fromEntries(slots) },
        });
      } catch (error) {
        if (error.message !== "SCAN_MISMATCH") throw error;
        await refresh();
        problem(
          Error(
            "인수 격리 · 승인 문서와 실물이 다릅니다. 차이를 확인하고 다시 대조하세요.",
          ),
        );
      }
    });
  }
}
function maintenance(a) {
  configurePM(a);
  realismView.equipment(a);
  const enabled = !!a.auto_pm?.enabled;
  $("autoPMInfo").textContent =
    (enabled ? "사용 중" : "사용 안 함") +
    " · 정비 후 누적 " +
    a.age +
    " / " +
    a.auto_pm.limit_wafers +
    "장 · 정비 " +
    a.auto_pm.duration_min +
    "분" +
    (a.auto_pm
      ? " · 설정자 " +
        (a.auto_pm.actor === "SYSTEM" ? "시스템 기본값" : a.auto_pm.actor)
      : "");
  $("autoPM").textContent = enabled ? "자동 정비 해제" : "자동 정비 사용";
  action("autoPM", "SET_AUTO_PM", () =>
    change("SET_AUTO_PM", a, { enabled: !enabled }),
  );
  if (a.automatic_services?.length)
    table("autoPMHistory", a.automatic_services, [
      "start_ms",
      "end_ms",
      "age",
      "actor",
    ]);
  else $("autoPMHistory").replaceChildren();
  action(
    "bookPM",
    "SET_PM",
    () =>
      change("SET_PM", a, {
        scope: "TOOL",
        start_ms: +$("pmStart").value,
        end_ms: +$("pmEnd").value,
      }),
    a.status === "IDLE",
  );
  const size = +master.tools[a.id].batch_slots;
  $("dummyEditor").hidden = !(size > 1);
  if (!(size > 1)) return;
  const list = Array.from({ length: size }, (_, i) => {
    const slot = i + 1;
    return {
      slot,
      id: "D-" + a.id + "-" + String(slot).padStart(2, "0"),
      status: "APPROVED",
      uses: 0,
      ...a.dummies?.[slot],
    };
  });
  choices(
    "dummySlot",
    list.map((d) => [String(d.slot)]),
  );
  const selected = () => {
    const slot = +$("dummySlot").value;
    const d = list[slot - 1];
    $("dummyStatus").value = d.status;
    $("dummyLimit").value = d.limit ?? "";
    $("dummyReason").value = "";
    const history = values(state.jobs)
      .filter((j) => j.tool === a.id && j.boat?.[slot - 1]?.dummy)
      .map((j) => ({ ...j, dummy: j.boat[slot - 1].dummy }));
    table("heatHistory", history, [
      "dummy",
      "step",
      "lot",
      "recipe",
      "params",
      "start_ms",
      "end_ms",
    ]);
  };
  $("dummySlot").onchange = selected;
  selected();
  table("dummyList", list, [
    "slot",
    "id",
    "status",
    "uses",
    "limit",
    "reason",
    "actor",
  ]);
  action(
    "setDummy",
    "SET_DUMMY",
    async () => {
      const reason = $("dummyReason").value.trim();
      if (!reason) return problem(Error("자격 변경 사유를 입력하세요."));
      const status = $("dummyStatus").value;
      if (
        ["RETIRED", "REPLACE"].includes(status) &&
        !confirm("기존 Dummy를 폐기합니다. 계속할까요?")
      )
        return;
      await send(
        "SET_DUMMY",
        a,
        {
          slot: +$("dummySlot").value,
          status,
          limit: $("dummyLimit").value ? +$("dummyLimit").value : null,
        },
        false,
        reason,
      );
      await refresh();
    },
    a.status === "IDLE",
  );
}

function mes() {
  $("lotForm").querySelector("button").disabled =
    !can("CREATE_LOT") ||
    master.flows[$("profile").value].some((k) => !master.steps[k].choices);
  choices(
    "lot",
    values(state.lots).map((l) => [l.id, l.id + " · " + l.plan_rev]),
  );
  const l = state.lots[$("lot").value];
  $("inBookOne").disabled = !can("BOOK_INTAKE") || !l || l.state !== "CREATED";
  renderLineage(l);
  renderMesTrials(l);
  const sources =
    l?.state === "CREATED" && !l.snapshot && l.plan_rev !== "FULL"
      ? values(state.lots).filter(
          (other) =>
            other.state === "DONE" &&
            other.lifecycle === "MODULE_DONE" &&
            !other.holds.length &&
            other.snapshot?.model_rev === state.model &&
            master.steps[other.steps.at(-1)].successor === l.steps[0] &&
            JSON.stringify(values(other.slot_map).sort()) ===
              JSON.stringify(values(l.slot_map).sort()),
        )
      : [];
  if ($("snapshotFrom").dataset.lot !== l?.id) $("snapshotFrom").value = "";
  $("snapshotFrom").dataset.lot = l?.id || "";
  choices("snapshotFrom", [
    ["", "모델로 계산"],
    ...sources.map((other) => [
      other.id,
      other.id + " · " + other.steps.at(-1) + " 종료 물성 복제",
    ]),
  ]);
  $("snapshotChoice").hidden = !sources.length;
  const source = sources.find((other) => other.id === $("snapshotFrom").value);
  $("importState").textContent = source ? "물성 복제" : "선행 상태 계산";
  const showPrior = !state.rms && l?.plan_rev === "M15" && !l.snapshot && !source;
  $("priorChoice").hidden = !showPrior;
  const prior = showPrior ? $("prior").value : "";
  $("failureChoice").hidden = !prior;
  choices("failUid", [
    ["", "실패 없음"],
    ...(l?.uids || []).map((uid) => [uid, uid + " · 실패"]),
  ]);
  action(
    "importState",
    "IMPORT_STATE",
    () =>
      change("IMPORT_STATE", l, {
        source: source ? "LOT_OUTPUT" : "SIM_INPUT",
        ...(source ? { source_lot: source.id, source_rev: source.rev } : {}),
        model_rev: prior ? user.p2_model : state.model,
        uid_map: l.slot_map,
        units: prior ? "F07" : "F08",
        ...(prior ? { prior } : {}),
        ...(prior && $("failUid").value
          ? { fail_uid: $("failUid").value }
          : {}),
      }),
    !!l && !l.snapshot && l.plan_rev !== "FULL" && l.state === "CREATED",
  );
  action(
    "releaseLot",
    "RELEASE_LOT",
    () =>
      change("RELEASE_LOT", l, {
        plan_rev: l.plan_rev,
        ready_ms: state.ms,
        handoff: !l.steps.includes("M22.01") ? "AUTO" : $("handoff").value,
        ...(!$("autoSplitBox").hidden && $("autoSplit").checked
          ? { auto_split: true }
          : {}),
        ...(!$("sortStops").hidden
          ? {
              sort_stops: [
                ...$("sortStops").querySelectorAll("input:checked"),
              ].map((c) => c.value),
            }
          : {}),
      }),
    !!l &&
      !trialWaiting(l) &&
      l.state === "CREATED" &&
      (l.plan_rev === "FULL" || !!l.snapshot),
  );
  action(
    "hold",
    "HOLD",
    () => {
      const code = prompt("보류 사유");
      if (code) return change("HOLD", l, { scope: "LOT", reason_code: code });
    },
    !!l && l.state !== "DONE" && !l.sorting && !l.disposition,
  );
  $("mesDispatchBar").hidden = !l;
  if (l) $("mesPriority").textContent = dispatchSummary(l);
  $("lotDetail").replaceChildren();
  storage(l);
  realismView.lot(l);
  $("handoffChoice").hidden =
    !l || l.state !== "CREATED" || !l.steps.includes("M22.01");
  $("shipping").hidden = $("thermal").hidden = true;
  const context = JSON.stringify([run, l?.id, l?.snapshot?.id]);
  if ($("shipping").dataset.context !== context) {
    $("shipping").dataset.context = context;
    $("manifestPanel").open = false;
    for (const id of [
      "evidence",
      "scanCarrier",
      "scanSlots",
      "reviewEvidence",
      "irEvidence",
      "washReason",
      "lower",
      "loss",
    ])
      $(id).value = "";
    $("handoff").value = "AUTO";
  }
  if (!l) {
    $("jobs").replaceChildren();
    return;
  }
  thermal(l);
  shipping(l);
  $("lotDetail").textContent = [
    l.lifecycle,
    l.state,
    l.auto_split &&
      (l.children
        ? "분할 완료 · " + l.children.join(", ")
        : "M19 자동 분할 승인 · " + l.auto_split.actor),
    waits[l.wait] || l.wait,
    l.location && l.location + (l.port ? " #" + l.port : ""),
    l.carrier,
    l.snapshot?.source,
    l.snapshot?.source_lot &&
      "원본 " + l.snapshot.source_lot + " · " + l.snapshot.source_step,
    l.snapshot?.id && "Snapshot " + l.snapshot.id.slice(0, 12),
    l.snapshot?.prior && "P2 · " + l.snapshot.prior,
    l.snapshot?.fail_uid && l.snapshot.fail_uid + " · S06 실패 실습",
    ...l.uids,
  ]
    .filter(Boolean)
    .join(" · ");
  for (const id of l.holds) {
    const h = state.holds[id],
      b = node("button", h.code + " 해제");
    if (
      id === l.transfer?.hold ||
      id === l.read_hold ||
      id === l.inline_review?.hold ||
      (h.code === "Q_TIME" && h.actor === "SYSTEM")
    ) {
      $("lotDetail").append(node("strong", " · " + h.code));
      continue;
    }
    if (h.job) b.textContent = "작업 재개 승인 · " + h.job;
    b.disabled =
      !can("RELEASE") ||
      (h.job && state.equipment[state.jobs[h.job].tool].status !== "REVIEW");
    b.onclick = () => {
      const evidence = prompt("해제 근거");
      if (evidence) return change("RELEASE", h, { hold_id: id, evidence });
    };
    $("lotDetail").append(b);
  }
  table(
    "jobs",
    l.jobs.map((k) => state.jobs[k]),
    [
      "step",
      "visit",
      "group_id",
      "state",
      "tool",
      "recipe",
      "attempt",
      ...(l.trial_ids ? ["cohort", "batch_uids", "lot_eps"] : []),
      "target_uid",
      "rework",
      "eps",
      "start_ms",
      "end_ms",
      "params",
      "resources",
    ],
    l.id,
  );
}
$("expForm").onsubmit = async (event) => {
  event.preventDefault();
  const { name, title, objective } = formData(event);
  await change(
    "CREATE_EXP",
    { id: name, rev: 0 },
    {
      title,
      objective,
      scope: $("scope").value,
      ...($("useMode").value === "READ"
        ? {
            read_samples: Array.from(
              $("readSamples").selectedOptions,
              (o) => o.value,
            ),
          }
        : {}),
    },
  );
  $("exp").value = name;
  $("exp").onchange();
};
$("exp").onchange = () => {
  editorBase = null;
  choices("variant", []);
  choices("restriction", []);
  $("targets").replaceChildren();
  $("waferGroups").replaceChildren();
  planContext = null;
  eco();
};
function eco() {
  renderTrials();
  readOptions();
  $("expForm").querySelector("button").disabled = !can("CREATE_EXP");
  choices(
    "exp",
    values(state.experiments)
      .filter((e) => !e.lot_scope)
      .map((e) => [e.id, e.id + " · " + e.title]),
  );
  const e = state.experiments[$("exp").value];
  if (editorBase && editorBase.id === e?.id && editorBase.rev !== e.rev) {
    if (!$("conflict").open) return reviewConflict(editorBase, readDraft());
    return;
  }
  editorBase = e?.status === "DRAFT" ? e : null;
  $("design").hidden = e?.status !== "DRAFT";
  $("phase").textContent = e?.status || "";
  $("approval").replaceChildren();
  $("expDetail").replaceChildren();
  $("sharing").hidden = $("instructions").hidden = true;
  if (!e) return;
  sharing(e);
  const eligible = values(state.lots).filter(
    (l) =>
      l.plan_rev === e.scope &&
      l.state === "CREATED" &&
      !l.jobs.length &&
      !trialWaiting(l),
  );
  const steps = e.flow || master.flows[e.scope],
    last = steps.at(-1);
  choices("variant", [
    ["", "기본 POR"],
    ...values(master.variants)
      .filter((v) => steps.includes(v.step))
      .sort((a, b) => a.step.localeCompare(b.step))
      .map((v) => [
        v.id,
        v.step +
          " " +
          master.steps[v.step].action_ko +
          " · " +
          conditionName(v),
      ]),
  ]);
  choices("restriction", [
    ["", "전체 적격 장비"],
    ...(master.steps[last]?.choices.split("|") || []).map((k) => [k]),
  ]);
  const priorGroups =
    planContext && JSON.parse(planContext)[1] === e.id
      ? storedGroups()
      : savedGroups(e);
  loadPlan(e);
  $("p2Help").hidden = e.scope !== "M15";
  const checked = new Map(
    [...$("targets").querySelectorAll("input")].map((c) => [
      c.value,
      c.checked,
    ]),
  );
  const arms = new Map(
    [...$("targets").querySelectorAll("select")].map((el) => [
      el.dataset.lot,
      el.value,
    ]),
  );
  const savedConditions = new Map(
    [...$("targets").querySelectorAll("input")].map((box) => [
      box.value,
      splitConditions(box),
    ]),
  );
  const expanded = new Set(
    [...$("targets").querySelectorAll("details[open]")].map(
      (el) => el.dataset.lot,
    ),
  );
  $("targets").replaceChildren();
  $("multiHelp").hidden = true;
  for (const l of eligible) {
    const label = node("label", l.id + " · " + l.qty + "장"),
      box = node("input", "");
    box.type = "checkbox";
    box.value = l.id;
    box.checked = checked.get(l.id) ?? e.lots.includes(l.id);
    label.prepend(box);
    $("targets").append(label);
    if (e.scope === "M20") {
      const gas = node("select", "");
      gas.dataset.lot = l.id;
      gas.setAttribute("aria-label", l.id + " 가스");
      gas.add(new Option("Plan 열처리", ""));
      gas.add(new Option("N₂", master.steps["M21.01"].recipe));
      for (const v of values(master.variants).filter(
        (v) => v.step === "M21.01",
      ))
        gas.add(new Option(conditionName(v), v.id));
      gas.value =
        arms.get(l.id) ?? e.rows.find((r) => r.lot === l.id)?.recipe ?? "";
      box.gas = gas;
      $("targets").append(gas);
    }
    if (!l.snapshot?.prior && e.scope !== "M20") {
      const variants = values(master.variants).filter((v) =>
        steps.includes(v.step),
      );
      if (variants.length) {
        $("multiHelp").hidden = false;
        const panel = node("details", "");
        panel.dataset.lot = l.id;
        panel.open = expanded.has(l.id);
        panel.append(node("summary", l.id + " · Lot별 조건"));
        box.conditions = [];
        const prior =
          savedConditions.get(l.id) ??
          e.rows.find((r) => r.lot === l.id)?.conditions ??
          {};
        for (const key of [...new Set(variants.map((v) => v.step))].sort()) {
          const field = node(
              "label",
              key + " " + master.steps[key].action_ko + " ",
            ),
            sel = node("select", "");
          sel.dataset.step = key;
          sel.add(new Option("공통 Plan", ""));
          sel.add(new Option("기본 POR", master.steps[key].recipe));
          for (const v of variants.filter((v) => v.step === key))
            sel.add(new Option(conditionName(v), v.id));
          sel.value = prior[key] || "";
          box.conditions.push(sel);
          field.append(sel);
          panel.append(field);
        }
        $("targets").append(panel);
      }
    }
    if (l.snapshot?.prior) {
      label.append(node("span", " · " + l.snapshot.prior));
      const select = node("select", "");
      select.dataset.lot = l.id;
      select.setAttribute("aria-label", l.id + " 실험군");
      select.add(new Option("REF · POR", "REF"));
      select.add(new Option("EXP · SELECT", "EXP"));
      select.value =
        arms.get(l.id) ||
        e.rows.find((row) => row.lot === l.id)?.group_id ||
        "REF";
      box.arm = select;
      $("targets").append(select);
    }
  }
  renderGroups(steps, priorGroups);
  action("patch", "EDIT_PLAN", () => {
    const v = master.variants[$("variant").value];
    return change("EDIT_PLAN", e, {
      base_rev: e.plan_rev,
      scope: e.scope,
      patch: v ? { [v.step]: v.id } : {},
      ...planVisits.read(),
    });
  });
  action(
    "split",
    "EDIT_SPLIT",
    () => {
      const tools = $("restriction").value
        ? [$("restriction").value]
        : master.steps[last].choices.split("|");
      if (
        JSON.stringify(planVisits.read()) !== JSON.stringify(storedPlan(e)) ||
        $("variant").value !== (values(e.patch)[0] || "")
      )
        return problem(Error("변경한 Plan을 먼저 저장하세요."));
      const fullRows = [...$("targets").querySelectorAll("input:checked")].map(
        (b) => ({
          lot: b.value,
          target: state.lots[b.value].uids,
          step: last,
          group_id:
            b.arm?.value ||
            (Object.keys(e.patch).length ||
            Object.keys(splitConditions(b)).length
              ? "EXP"
              : "REF"),
          ...(Object.keys(splitConditions(b)).length
            ? { conditions: splitConditions(b) }
            : {}),
          tools,
          ...(b.gas?.value
            ? {
                step: "M21.01",
                tools: master.steps["M21.01"].choices.split("|"),
                recipe: b.gas.value,
              }
            : {}),
        }),
      );
      const rows = groupedRows(fullRows, tools, last);
      if ($("restriction").value && rows.some((r) => r.recipe)) {
        return problem(
          Error(
            "Lot별 열처리를 지정할 때는 최종 장비를 전체 적격 장비로 두세요. 발행 후 별도의 개정으로 최종 장비를 지정할 수 있습니다.",
          ),
        );
      }
      if (rows.some((r) => state.lots[r.lot].snapshot?.prior)) {
        if (!rows.every((r) => state.lots[r.lot].snapshot?.prior))
          return problem(Error("P2 Lot끼리 선택하세요."));
        if (
          rows.some((r) => r.group_id === "EXP") !==
          (e.patch["M15.05"] === "M15.SELECT@1")
        )
          return problem(
            Error(
              "EXP가 있으면 M15.SELECT@1, REF만 있으면 기본 POR로 Plan을 저장하세요.",
            ),
          );
      }
      return change("EDIT_SPLIT", e, { rows, criteria: $("criteria").value });
    },
    !!last,
  );
  const lots = (e.issued_lots || e.lots).map((k) => state.lots[k]);
  const next = {
    DRAFT: ["SUBMIT", "신청", { plan_rev: e.plan_rev, split_rev: e.split_rev }],
    SUBMITTED: ["AUTO_ALLOCATE", "자동 배정", {}],
    RESERVED: ["AUTO_ALLOCATE", "자동 배정", {}],
    ALLOCATED: [
      "APPROVE",
      "ENGR 승인",
      { content_hash: e.hash, decision: "APPROVE" },
    ],
    APPROVED: [
      "ISSUE",
      "EPS 발행",
      {
        approval_ids: [
          e.hash,
          ...values(e.co_approvals || {}).map((a) => a.id),
        ],
        expected_revs: e.lot_revs,
      },
    ],
    EXPIRED: ["REOPEN", "재작성", { source_rev: e.rev }],
    RETURNED: ["REOPEN", "재작성", { source_rev: e.rev }],
  }[e.status];
  if (next) {
    const [op, label, args] = next,
      b = node("button", label);
    b.className = "accent";
    b.disabled =
      !can(op) ||
      (op === "SUBMIT" && !lots.length) ||
      (["APPROVE", "SUBMIT", "REOPEN"].includes(op) && e.pi !== user.actor) ||
      (op === "ISSUE" &&
        Object.keys(e.joint || {}).some((k) => !e.co_approvals[k]));
    const proceed = (participate = false) => {
      if (
        op === "SUBMIT" &&
        (JSON.stringify(planVisits.read()) !== JSON.stringify(storedPlan(e)) ||
          $("variant").value !== (values(e.patch)[0] || ""))
      ) {
        return problem(Error("변경한 Plan과 Split을 저장한 뒤 신청하세요."));
      }
      if (op === "SUBMIT" && $("waferGroups").dataset.edited === "yes")
        return problem(
          Error("Wafer 배정이 변경되었습니다. Split을 다시 저장하세요."),
        );
      if (op === "SUBMIT" || op === "AUTO_ALLOCATE") {
        const joint = Array.from(
          $("sharing").querySelectorAll("input:checked"),
          (el) => el.value,
        );
        if (participate && joint.length)
          return problem(
            Error("공동 참여 신청 시 주관할 실험 선택을 해제하세요."),
          );
        return change(
          op,
          e,
          participate ? { ...args, allocation: "manual" } : { ...args, joint },
        );
      }
      if (
        op !== "ISSUE" ||
        confirm(
          e.title +
            " · " +
            e.rows
              .map((r) =>
                r.destination
                  ? r.lot +
                    " → " +
                    r.destination.id +
                    " (" +
                    r.target.length +
                    "장)"
                  : r.lot,
              )
              .join(", ") +
            " 발행",
        )
      )
        return change(op, e, args);
    };
    b.onclick = () => proceed();
    $("approval").append(b);
    if (op === "SUBMIT" && !savedGroups(e).length) {
      const partner = node("button", "공동 참여 신청");
      partner.disabled = b.disabled;
      partner.onclick = () => proceed(true);
      $("approval").append(
        partner,
        node(
          "small",
          "공동 참여 신청은 주관 실험이 신청될 때 함께 배정됩니다.",
        ),
      );
    }
  } else if (e.status === "ISSUED") {
    instructions(e, lots);
    if (lots[0]?.snapshot?.prior) {
      const b = node("button", "P2 비교 열기");
      b.onclick = () => {
        choices("p2Experiment", [[e.id]]);
        $("filterLot").value = $("filterUid").value = "";
        choices("resultExp", [[e.id]]);
        $("asof").value = "";
        page(3);
      };
      $("approval").append(b);
    }
    for (const l of lots) {
      const b = node("button", l.id + " MES 열기");
      b.onclick = () => {
        page(1);
        $("lot").value = l.id;
        mes();
      };
      $("approval").append(b);
    }
  }
  if (["ISSUED", "REFERENCED"].includes(e.status)) {
    const view = node("button", "실험 관측 보기");
    view.onclick = () => {
      $("filterLot").value = $("filterUid").value = "";
      choices("resultExp", [[e.id]]);
      $("asof").value = "";
      page(3);
    };
    $("approval").append(view);
  }
  $("expDetail").textContent = [
    e.objective,
    "ENGR " + e.pi,
    e.scope,
    "Plan " + e.plan_rev,
    e.flow &&
      "방문 " +
        e.flow.length +
        "개 · 중단 " +
        e.stops.map((i) => i + 1 + "번 " + e.flow[i]).join(", "),
    e.flow && e.flow.join(" → "),
    JSON.stringify(e.patch),
    e.spare_lots?.length && "다음 실험용 예비 Lot " + e.spare_lots.join(", "),
    e.criteria,
    e.status === "RESERVED" ? "예약 만료 " + e.expires + " ms" : "",
    e.hash,
  ]
    .filter(Boolean)
    .join(" · ");
  const box = node("div", "");
  box.id = "groups";
  $("expDetail").append(box);
  if (e.read_samples) box.textContent = "READ · " + e.read_samples.join(" · ");
  else
    table("groups", e.rows, [
      "group_id",
      "lot",
      "destination",
      "step",
      "recipe",
      "conditions",
      "tools",
      "target",
    ]);
}
const nm = (value, digits = 5) => (value == null ? "—" : value.toFixed(digits));
$("p2Experiment").onchange = results;
async function compareP2(ms, items) {
  const experiments = values(state.experiments).filter(
    (e) =>
      e.scope === "M15" &&
      e.status === "ISSUED" &&
      (!$("resultExp").value || e.id === $("resultExp").value) &&
      e.issued_ms <= ms &&
      state.lots[e.lots[0]].snapshot?.prior,
  );
  choices(
    "p2Experiment",
    experiments.map((e) => [e.id, e.id + " · " + e.title]),
  );
  $("comparison").hidden = !experiments.length;
  if (!experiments.length) return;
  const key = $("p2Experiment").value;
  const r = await query(
    "p2?experiment=" + encodeURIComponent(key) + "&as_of=" + ms,
  );
  if (key !== $("p2Experiment").value) return;
  const stats = $("p2Stats");
  stats.replaceChildren();
  for (const [label, value] of [
    ["유효 / 계획", r.valid + " / " + r.expected],
    ["시도 · 실패", r.attempts + " · " + r.failed],
    ["EXP − REF (nm)", nm(r.groups[0].delta_nm)],
    ["반복 표준편차 (nm)", nm(r.repeat_sd_nm, 3)],
  ]) {
    const item = node("div", label);
    item.append(node("b", value));
    stats.append(item);
  }
  const status = {
    RESIDUE_REQUIRED: "잔류 검사 필요",
    RESIDUE_REVIEW: "잔류 의심 · 검토 필요",
    INSPECTED: "잔류 검사 확인",
  }[r.residue];
  $("p2Review").textContent = [
    r.valid < r.expected ? "중간 집계" : "계측 완료",
    r.unresolved.length ? "재측정 필요 " + r.unresolved.length + "건" : "",
    status + " " + r.inspected + " / " + r.expected / 26 + "장",
    r.groups[0].delta_nm == null ? "양쪽 군의 공개값이 필요합니다." : "",
  ]
    .filter(Boolean)
    .join(" · ");
  $("p2Review").className = r.residue === "INSPECTED" ? "" : "warning";
  for (const missing of r.unresolved) {
    const button = node(
      "button",
      missing.uid + " · " + missing.site + " 실패 보기",
    );
    button.onclick = async () => {
      $("sample").value = missing.sample;
      await loadSample();
      $("point").value = missing.obs_id;
      showReading();
      $("reading").scrollIntoView({ block: "center" });
    };
    $("p2Review").append(" ", button);
  }
  table(
    "p2Groups",
    r.groups.map((g) => ({
      "선행 장비": g.prior === "ALL" ? "전체" : g.prior,
      "유효 / 계획": g.valid + " / " + g.expected,
      REF: nm(g.ref_nm),
      EXP: nm(g.exp_nm),
      "EXP − REF": nm(g.delta_nm),
    })),
    ["선행 장비", "유효 / 계획", "REF", "EXP", "EXP − REF"],
  );
  table(
    "p2Lots",
    r.lots.map((l) => ({
      ...l,
      "평균 (nm)": nm(l.mean_nm),
      "유효 / 계획": l.valid + " / " + l.expected,
    })),
    ["lot", "arm", "prior", "평균 (nm)", "유효 / 계획", "recipe", "eps"],
  );
  const lines = $("p2Lots").querySelectorAll("tbody tr");
  r.lots.forEach((lot, i) => {
    const matches = items.filter((p) => p.lot === lot.lot);
    if (!matches.length) return;
    const b = node("button", "관측 보기");
    b.onclick = () => {
      $("sample").value = matches[0].id;
      return loadSample().then(() =>
        $("reading").scrollIntoView({ block: "center" }),
      );
    };
    lines[i].cells[0].append(" ", b);
  });
}

function showReading() {
  const row = records.find((r) => r.obs_id === $("point").value);
  if (!row) return;
  plotReadings(row);
  const lot = state.lots[row.lot],
    retry = lot.remeasure;
  $("readingTitle").textContent = row.uid + " · " + row.arm + " · " + row.prior;
  $("readingInfo").textContent = [
    row.experiment,
    row.etch_recipe,
    row.etch_tool,
    row.chamber,
    "선행 처리 " + row.age + "장",
    row.etch_eps,
    row.retry_of && "재측정",
  ]
    .filter(Boolean)
    .join(" · ");
  const current = !$("asof").value;
  if (row.revisions?.length) {
    table("readHistory", row.revisions, [
      "rev",
      "value",
      "ms",
      "actor",
      "reason",
      "source",
    ]);
  } else $("readHistory").replaceChildren();
  $("readingStatus").textContent = [
    row.site && row.site + " (" + row.x_mm + ", " + row.y_mm + ") mm",
    row.reason,
    row.source,
    row.actor,
    "개정 " + row.rev,
    row.quality === "FAILED" &&
      current &&
      (retry
        ? {
            WAITING: "장비 대기",
            RUNNING: "재측정 중",
            DONE: "재측정 완료 · 별도 공개 기록 확인",
          }[retry.status]
        : "재측정 요청 후 재생하세요."),
    !current && "과거 조회 중 · 수정하려면 공개 시점을 비우고 조회하세요.",
  ]
    .filter(Boolean)
    .join(" · ");
  action(
    "retryRead",
    "REQUEST_REMEASURE",
    () => {
      const reason = prompt("재측정 요청 사유");
      if (reason?.trim())
        return change(
          "REQUEST_REMEASURE",
          { id: row.obs_id, rev: row.rev },
          { metric: row.metric, repeat_id: row.repeat_id, reason },
        );
    },
    current && row.quality === "FAILED" && !retry && state.status !== "CLOSED",
  );
  const residue = row.metric === "RESIDUE";
  $("correctRead").textContent = residue ? "잔류 검사 기록" : "QA 정정";
  action(
    "correctRead",
    "CORRECT",
    () => {
      const raw = prompt(
        residue
          ? "검사 결과를 CLEAR 또는 REVIEW로 입력하세요."
          : "정정할 ILD 손실 (nm)",
      );
      if (!raw?.trim()) return;
      const value = residue ? raw.trim().toUpperCase() : Number(raw);
      if (
        residue ? !["CLEAR", "REVIEW"].includes(value) : !Number.isFinite(value)
      )
        return problem(Error("입력한 값을 확인하세요."));
      const source = prompt("검사 또는 정정 근거 문서");
      if (!source?.trim()) return;
      const reason = prompt("기록 사유");
      if (reason?.trim())
        return change(
          "CORRECT",
          { id: row.obs_id, rev: row.rev },
          {
            supersedes: row.version,
            reason,
            evidence: { value, unit: row.unit, source },
          },
        );
    },
    current && row.quality !== "FAILED" && state.status !== "CLOSED",
  );
}
$("point").onchange = showReading;

function filter() {
  return (
    ($("filterLot").value.trim()
      ? "&lot=" + encodeURIComponent($("filterLot").value.trim())
      : "") +
    ($("filterUid").value.trim()
      ? "&uid=" + encodeURIComponent($("filterUid").value.trim())
      : "") +
    ($("asof").value ? "&as_of=" + $("asof").value : "") +
    ($("resultExp").value
      ? "&experiment=" + encodeURIComponent($("resultExp").value)
      : "")
  );
}
$("resultExp").onchange = results;
$("find").onclick = results;
$("sample").onchange = () => {
  selected = 0;
  return loadSample();
};
async function results() {
  const scope = run,
    filters = filter();
  choices("resultExp", [
    ["", "전체 · 중복 제외"],
    ...values(state.experiments)
      .filter((e) => ["ISSUED", "REFERENCED"].includes(e.status))
      .map((e) => [e.id, e.id + " · " + e.title]),
  ]);
  const data = await query("results?" + filter());
  if (scope !== run || filters !== filter()) return;
  updateMonitoringResults(data.as_of_ms);
  electricalView.update(data, filters);
  $("yieldPanel").hidden = !data.items.some((p) => p.step === "M23.01");
  if (
    $("yieldPanel").dataset.context !==
    JSON.stringify([run, filters, data.items.length, data.items.at(-1)?.id])
  ) {
    clearYield();
    $("yieldPanel").dataset.context = JSON.stringify([
      run,
      filters,
      data.items.length,
      data.items.at(-1)?.id,
    ]);
  }
  $("summary").textContent =
    "공개 " +
    data.items.length +
    "건 · PASS " +
    (data.bins.PASS || 0) +
    " · FAIL " +
    (data.bins.FAIL || 0) +
    " · HOLD " +
    (data.bins.HOLD || 0) +
    " · 수율 " +
    (data.valid ? (data.yield_ratio * 100).toFixed(2) + "%" : "미정");
  choices(
    "sample",
    data.items.map((p) => [
      p.id,
      p.uid +
        " · " +
        p.step +
        (p.visit ? " · " + p.visit + "회차" : "") +
        (p.group_id ? " · " + p.group_id : "") +
        (p.retry_of ? " · 재측정" : "") +
        " · " +
        p.published_ms +
        " ms",
    ]),
  );
  await Promise.all([loadSample(), compareP2(data.as_of_ms, data.items)]);
}
async function loadSample() {
  const key = $("sample").value,
    scope = run,
    filters = filter();
  $("export").disabled = !key;
  const context = JSON.stringify([scope, key, filters]);
  if ($("raw").dataset.context !== context) {
    $("raw").dataset.context = context;
    $("plots").hidden = true;
    $("reading").hidden = true;
    $("raw").replaceChildren();
  }
  if (!key) return;
  const params = "sample=" + encodeURIComponent(key) + filter();
  const data = await query("observations?limit=1000&" + params);
  if (scope !== run || filters !== filter() || key !== $("sample").value)
    return;
  records = data.items;
  if (!records.length) {
    $("plots").hidden = true;
    $("reading").hidden = true;
    $("raw").replaceChildren();
    return;
  }
  const device = !!records[0].bin;
  const single = records[0].model === user.p2_model;
  $("reading").hidden = !single;
  if (single) {
    const initial =
      records.find((r) => r.quality === "FAILED") ||
      records.find((r) => r.metric === "RESIDUE") ||
      records[0];
    choices(
      "point",
      records.map((r) => [
        r.obs_id,
        r.site
          ? r.site +
            " · 반복 " +
            r.repeat_id +
            " · 시도 " +
            r.attempt +
            " · " +
            (r.value == null ? "실패" : nm(r.value, 3) + " nm")
          : "잔류 검사 · " + r.value,
      ]),
    );
    if ($("reading").dataset.sample !== key) {
      $("point").value = initial.obs_id;
      $("reading").dataset.sample = key;
    }
    showReading();
  }
  $("plots").hidden = !device;
  if (device) {
    if (selected >= records.length) selected = 0;
    applyBin();
  }
  renderRaw();
  $("export").onclick = async () => {
    const blob = await query("export.csv?" + params),
      link = node("a", "");
    link.href = URL.createObjectURL(blob);
    link.download = records[0].uid + "-" + records[0].step + ".csv";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 2000);
  };
}
function renderRaw() {
  const device = !!records[0]?.bin,
    single = records[0]?.model === user.p2_model;
  table("raw", device ? records.filter(matchesBin) : records, [
    "uid",
    "step",
    ...(device
      ? [
          "die_x",
          "die_y",
          "bin",
          "reasons",
          "vth_V",
          "ss_mVdec",
          "ion_uA",
          "ioff_pA",
          "ig_pA",
        ]
      : [
          ...(single ? ["site", "repeat_id", "attempt", "rev"] : []),
          "x_mm",
          "y_mm",
          "metric",
          "value",
          "unit",
          "quality",
          ...(single ? ["reason", "source", "actor", "ms", "supersedes"] : []),
        ]),
    "tool",
    "eps",
    "recipe",
    "measured_ms",
    "published_ms",
    "obs_id",
  ]);
}
async function plot() {
  const ctx = $("map").getContext("2d"),
    r = records[selected];
  ctx.clearRect(0, 0, 520, 520);
  const count = records.filter(matchesBin).length;
  $("dieCount").textContent =
    count +
    " / " +
    records.length +
    "개 위치 · " +
    ($("binFilter").value || "전체");
  $("traceDie").disabled = !count;
  records.forEach((p, i) => {
    const x = 260 + p.die_x * 17,
      y = 260 - p.die_y * 17;
    ctx.fillStyle = !matchesBin(p)
      ? "#dde6ea"
      : { PASS: "#16886e", FAIL: "#d05e39", HOLD: "#7b8093" }[p.bin];
    ctx.fillRect(x - 7, y - 7, 14, 14);
    ctx.fillStyle = "#fff";
    ctx.fillText({ PASS: "●", FAIL: "◆", HOLD: "×" }[p.bin], x - 3, y + 3);
    if (i === selected) {
      ctx.lineWidth = 3;
      ctx.strokeRect(x - 8, y - 8, 16, 16);
    }
  });
  if (!r) {
    $("die").textContent = "해당 판정의 Die가 없습니다.";
    $("curve").getContext("2d").clearRect(0, 0, 540, 310);
    return;
  }
  $("die").textContent = [
    r.uid,
    "(" + r.die_x + ", " + r.die_y + ")",
    r.bin,
    ...r.reasons,
    r.vth_V + " V",
    r.ss_mVdec + " mV/dec",
    r.ion_uA + " µA",
    r.eps || r.recipe,
  ].join(" · ");
  const curve = await query(
    "curves?sample=" +
      encodeURIComponent(r.id) +
      "&index=" +
      selected +
      filter(),
  );
  if (records[selected] !== r) return;
  const c = $("curve").getContext("2d");
  c.clearRect(0, 0, 540, 310);
  c.font = "14px system-ui";
  c.fillStyle = "#264655";
  const max =
    Math.max(...curve.id_A.filter((v) => typeof v === "number")) * 1e6;
  for (let i = 0; i <= 5; i++) {
    c.fillText(i + " V", 59 + i * 88, 293);
    c.fillText(((max * i) / 5).toFixed(2), 7, 265 - i * 46);
    c.strokeStyle = "#e3eaed";
    c.beginPath();
    c.moveTo(60, 260 - i * 46);
    c.lineTo(505, 260 - i * 46);
    c.stroke();
  }
  c.fillText("µA", 8, 16);
  c.beginPath();
  c.lineWidth = 2;
  c.strokeStyle = "#087869";
  curve.id_A.forEach((v, i) => {
    if (typeof v === "number")
      c.lineTo(60 + curve.vg_V[i] * 88, 260 - (230 * v * 1e6) / max);
  });
  c.stroke();
}
function pick(x, y) {
  const i = records.findIndex(
    (r) => matchesBin(r) && r.die_x === x && r.die_y === y,
  );
  if (i >= 0) {
    selected = i;
    return plot();
  }
}
$("map").onclick = (e) => {
  const size = $("map").getBoundingClientRect();
  return pick(
    Math.round(((e.offsetX * 520) / size.width - 260) / 17),
    Math.round((260 - (e.offsetY * 520) / size.height) / 17),
  );
};
$("map").onkeydown = (e) => {
  const move = {
    ArrowUp: [0, 1],
    ArrowDown: [0, -1],
    ArrowLeft: [-1, 0],
    ArrowRight: [1, 0],
  }[e.key];
  if (move && records[selected]) {
    e.preventDefault();
    const r = records[selected];
    return pick(r.die_x + move[0], r.die_y + move[1]);
  }
};
async function admin() {
  if ($("branchPanel").open && can("CHECKPOINT") && state.status !== "AUTO")
    refreshChecks();
  if ($("unitPanel").open && $("unitPanel").dataset.tool !== $("tool").value)
    loadUsage("unit");
  $("masterEditor").hidden = !can("EDIT_MASTER");
  if (can("EDIT_MASTER")) {
    drawDesign();
    const catalog = await query("masters");
    $("versions").replaceChildren();
    for (const version of catalog.versions) {
      const row = node("p", version.id + " · " + version.changes + " ");
      if (!version.published && can("PUBLISH_MASTER")) {
        const button = node("button", "개정 발행");
        button.onclick = () => {
          if (confirm(version.id + " 발행"))
            return change(
              "PUBLISH_MASTER",
              { id: version.id, rev: 1 },
              { review_ids: [version.version], effective_ms: 0 },
            );
        };
        row.append(button);
      }
      $("versions").append(row);
    }
  }
  const a = state.equipment[$("tool").value];
  $("equipmentArea").hidden = !a;
  $("emptyFab").hidden = !!a;
  if (a) {
    action(
      "fail",
      "FAIL",
      () => {
        const cause = a.job
          ? prompt(a.job + " 진행을 중단합니다. 고장 원인을 입력하세요.")
          : "장비 점검";
        if (cause?.trim())
          return change("FAIL", a, {
            scope: "TOOL",
            cause,
            affected: a.job ? [a.job] : [],
          });
      },
      (a.status === "IDLE" ||
        (a.status === "RUN" &&
          state.jobs[a.job]?.state === "RUNNING" &&
          !Object.keys(a.unavailable || {}).length)) &&
        !a.pm.some(([, end]) => end > state.ms),
    );
    action(
      "repair",
      "REPAIR",
      () => change("REPAIR", a, { repair_record: "장비 점검 완료" }),
      a.status === "DOWN",
    );
    action(
      "qualify",
      "QUALIFY",
      () => change("QUALIFY", a, { scope: "TOOL", test_result: "PASS" }),
      a.status === "QUALIFY",
    );
    maintenance(a);
    renderPvd(a);
    table("asset", [a], ["id", "status", "job", "age", "pm", "rev"]);
    $("toolRecovery").hidden = state.jobs[a.job]?.state !== "INTERRUPTED";
    $("toolRecovery").textContent =
      a.job +
      " · " +
      (a.status === "REVIEW"
        ? "MES에서 QA가 작업 재개를 승인해야 합니다."
        : "수리 후 자격 합격을 기록하세요.");
    $("toolRecords").hidden = !a.service;
    table("toolService", a.service || [], [
      "ms",
      "op",
      "actor",
      "job",
      "cause",
      "repair_record",
      "test_result",
    ]);
  }
  renderTransport(a);
  const data = await query("events?after=" + cursor);
  table("events", data.items, [
    "position",
    "ms",
    "phase",
    "seq",
    "op",
    "target",
    "detail",
  ]);
  $("more").disabled = !data.next_cursor;
  $("more").onclick = () => {
    cursor = data.next_cursor;
    $("events").replaceChildren();
    return admin();
  };
  table("moves", values(state.moves), [
    "id",
    "generation",
    "vehicle",
    "lot",
    "carrier",
    "state",
    "source",
    "source_port",
    "dest",
    "port",
    "pickup_ms",
    "drop_ms",
    "returned_ms",
    "paused_ms",
    "cancellation",
    "path",
  ]);
  if (user.roles.includes("ADMIN")) {
    const log = await query("audit");
    table("audit", log.items, ["actor", "op", "target", "code", "ms", "utc"]);
  }
}
if (token)
  window.addEventListener("DOMContentLoaded", () => connect().catch(problem));

function plotReadings(selectedRow) {
  const canvas = $("p2Map"),
    ctx = canvas.getContext("2d");
  const readings = new Map();
  for (const row of records) {
    if (!row.site) continue;
    if (!readings.has(row.site))
      readings.set(row.site, {
        x: 300 + row.x_mm * 1.93,
        y: 300 - row.y_mm * 1.93,
        rows: [],
      });
    readings.get(row.site).rows.push(row);
  }
  ctx.clearRect(0, 0, 600, 600);
  ctx.beginPath();
  ctx.arc(300, 300, 289, 0, Math.PI * 2);
  ctx.fillStyle = "#edf4f7";
  ctx.fill();
  ctx.strokeStyle = "#a4b9c5";
  ctx.lineWidth = 2;
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(300, 11);
  ctx.lineTo(300, 589);
  ctx.moveTo(11, 300);
  ctx.lineTo(589, 300);
  ctx.stroke();
  ctx.textAlign = "center";
  for (const [site, { x, y, rows }] of readings) {
    const valid = rows.filter((r) => r.value !== null);
    const mean = valid.length
      ? valid.reduce((sum, r) => sum + r.value, 0) / valid.length
      : null;
    ctx.beginPath();
    ctx.arc(x, y, 48, 0, Math.PI * 2);
    ctx.fillStyle = valid.length === rows.length ? "#116e65" : "#a64517";
    ctx.fill();
    if (site === selectedRow.site) {
      ctx.strokeStyle = "#102a39";
      ctx.lineWidth = 6;
      ctx.stroke();
    }
    ctx.fillStyle = "#fff";
    ctx.font = "20px system-ui";
    ctx.fillText(site, x, y - 6);
    ctx.font = "bold 22px system-ui";
    ctx.fillText(nm(mean, 3), x, y + 21, 87);
  }
  canvas.onclick = (event) => {
    const rect = canvas.getBoundingClientRect();
    const px = ((event.clientX - rect.left) * 600) / rect.width,
      py = ((event.clientY - rect.top) * 600) / rect.height;
    for (const { x, y, rows } of readings.values()) {
      if (Math.hypot(px - x, py - y) > 48) continue;
      const next =
        (rows.findIndex((r) => r.obs_id === selectedRow.obs_id) + 1) %
        rows.length;
      $("point").value = rows[next].obs_id;
      showReading();
      break;
    }
  };
}

function renderLineage(l) {
  $("sortStops").hidden = !(
    l?.plan_rev === "FULL" &&
    l.state === "CREATED" &&
    !l.jobs.length &&
    !trialWaiting(l)
  );
  $("genealogy").hidden = !l;
  const split = $("autoSplit");
  $("autoSplitBox").hidden = $("sortStops").hidden || l?.qty <= 21;
  const key = JSON.stringify([run, l?.id, l?.slot_rev]);
  const stops = [...$("sortStops").querySelectorAll("input")];
  if (split.dataset.context !== key)
    for (const stop of stops) stop.checked = false;
  if (split.dataset.context !== key || $("autoSplitBox").hidden) {
    split.checked = false;
    split.dataset.context = key;
  }
  const updateSplit = () => {
    for (const stop of stops) stop.disabled = split.checked;
    split.disabled = stops.some((stop) => stop.checked);
    if (!$("autoSplitBox").hidden)
      $("autoSplitHelp").textContent = split.disabled
        ? "수동 재편 대기 지점 선택을 모두 해제하면 자동 분할을 사용할 수 있습니다."
        : "분할하지 않으면 M20 세정 전에 멈춥니다. 승인 시 Slot 순으로 " +
          Math.ceil(l.qty / 2) +
          "장과 " +
          Math.floor(l.qty / 2) +
          "장으로 나눕니다. 후공정 Sorter에서 두 FOUP을 배정하고 모의 스캔 후 진행합니다.";
  };
  for (const stop of stops) stop.onchange = updateSplit;
  split.onchange = updateSplit;
  updateSplit();
  const pr = l?.state === "PR_REVIEW";
  $("sortPanel").hidden = l?.state !== "AT_SORTER" && !pr;
  if (!l) return;
  const inventory = state.inventory;
  const wafers = values(inventory.wafers).filter((w) => w.path.includes(l.id));
  $("balance").textContent =
    "운전 전체 " +
    inventory.total +
    "장 · " +
    (inventory.balanced ? "수량 일치" : "수량 불일치") +
    " · " +
    Object.entries(inventory.counts)
      .map(([k, n]) => k + " " + n)
      .join(" · ");
  table(
    "waferList",
    wafers.map((w) => ({ ...w, path: w.path.join(" → ") })),
    [
      "uid",
      "root_lot",
      "root_slot",
      "lot",
      "home_slot",
      "location",
      "carrier",
      "slot",
      "lifecycle",
      "path",
    ],
    l.id,
  );
  const orders = values(state.sorts || {}).filter(
    (r) =>
      r.sources.includes(l.id) || r.destinations.some((d) => d.id === l.id),
  );
  const history = orders.map((r) => ({
    ...r,
    to: r.destinations.map((d) => d.id),
    mismatch: r.scans.filter((x) => Object.keys(x.diff).length).length,
  }));
  if (history.length)
    table("sortHistory", history, [
      "id",
      "op",
      "sources",
      "to",
      "status",
      "mismatch",
      "actor",
      "approval",
      "ms",
      "end_ms",
    ]);
  else $("sortHistory").replaceChildren();
  const requests = values(state.dispositions || {}).filter(
    (r) => r.lot === l.id,
  );
  if (requests.length)
    table("scrapHistory", requests, [
      "kind",
      "cause_job",
      "uid",
      "status",
      "requester",
      "reason",
      "approver",
      "evidence",
      "operator",
      "executed_ms",
    ]);
  else $("scrapHistory").replaceChildren();
  if ($("sortPanel").hidden) return;
  const order = state.sorts?.[l.sorting],
    request = state.dispositions?.[l.disposition];
  const context = JSON.stringify([run, l.id, l.rev, order?.rev, request?.rev]);
  const reset = context !== $("sortPanel").dataset.context;
  $("sortPanel").dataset.context = context;
  $("sortTitle").textContent = [
    l.checkpoint,
    l.location,
    l.grade,
    l.qty + "장",
    pr ? "식각 전 PR 검토" : "재편 대기",
  ].join(" · ");
  $("sortPlan").hidden = pr || !!order || !!request;
  $("resumePr").hidden = !pr || !!request;
  action(
    "resumePr",
    "RESUME_LOT",
    () => change("RESUME_LOT", l),
    pr && !l.holds.length && !request,
  );
  $("sortScan").hidden = !order;
  $("scrapPanel").hidden = !!order;
  if (order) {
    renderSortScan(order, reset);
    return;
  }
  if (reset) {
    $("sortEvidence").value = "";
    $("scrapReason").value = "";
    $("sortKind").value = l.qty > 1 ? "SPLIT" : "MERGE";
    $("childCount").value = "2";
    $("scrapPanel").open = pr || !!request;
  }
  const others = values(state.lots).filter(
    (o) =>
      o.id !== l.id && o.state === "AT_SORTER" && !o.sorting && !o.disposition,
  );
  choices(
    "mergeLot",
    others.map((o) => [
      o.id,
      [o.id, o.checkpoint, o.grade, o.qty + "장"].join(" · "),
    ]),
  );
  const layout = () => sortLayout(l);
  for (const id of ["sortKind", "childCount", "mergeLot"])
    $(id).onchange = layout;
  if (!pr && (reset || !$("assignment").children.length)) layout();
  action(
    "resumeLot",
    "RESUME_LOT",
    () => change("RESUME_LOT", l),
    !l.holds.length && !request,
  );
  renderScrap(l, request);
}

function sortLayout(l) {
  const split = $("sortKind").value === "SPLIT";
  $("mergeChoice").hidden = split;
  $("splitCount").hidden = !split;
  const other = state.lots[$("mergeLot").value];
  const sources = split || !other ? [l] : [l, other];
  const uids = sources.flatMap((x) => x.uids);
  const count = split ? +$("childCount").value : 1;
  $("destinations").replaceChildren();
  const dests = Array.from({ length: count }, (_, i) => {
    const pair = {};
    for (const [field, label] of [
      ["id", "새 Lot"],
      ["carrier", "새 FOUP"],
    ]) {
      const block = node("label", label + " " + (i + 1));
      const input = node("input", "");
      input.value =
        (field === "id" ? l.id : l.carrier) + (split ? "-" + (i + 1) : "-M");
      pair[field] = input;
      block.append(input);
      $("destinations").append(block);
    }
    return pair;
  });
  table(
    "assignment",
    uids.map((uid) => ({
      UID: uid,
      "현재 Slot": state.inventory.wafers[uid].home_slot,
    })),
    ["UID", "현재 Slot", "목적 Lot", "새 Slot"],
  );
  const numbers = Array(count).fill(0);
  const rows = [...$("assignment").querySelectorAll("tbody tr")].map(
    (tr, i) => {
      const dest = node("select", ""),
        slot = node("input", "");
      for (let n = 0; n < count; n++)
        dest.add(new Option("Lot " + (n + 1), String(n)));
      const group = Math.floor((i * count) / uids.length);
      dest.value = String(group);
      dest.disabled = !split;
      slot.type = "number";
      slot.min = 1;
      slot.max = 25;
      slot.value = ++numbers[group];
      dest.setAttribute("aria-label", uids[i] + " 목적 Lot");
      slot.setAttribute("aria-label", uids[i] + " 새 Slot");
      tr.cells[2].append(dest);
      tr.cells[3].append(slot);
      return { uid: uids[i], dest, slot };
    },
  );
  function update() {
    const destinations = dests.map((pair) => ({
      id: pair.id.value.trim(),
      carrier: pair.carrier.value.trim(),
      slot_map: Object.create(null),
    }));
    for (const r of rows)
      destinations[+r.dest.value].slot_map[r.uid] = +r.slot.value;
    const groups = destinations.map((d) => Object.keys(d.slot_map));
    const compatible =
      split ||
      (other && other.grade === l.grade && other.checkpoint === l.checkpoint);
    const valid = destinations.every((d) => {
      const slots = values(d.slot_map);
      return (
        slots.length > 0 &&
        slots.every((s) => Number.isInteger(s) && s >= 1 && s <= 25) &&
        new Set(slots).size === slots.length
      );
    });
    $("sortCount").textContent =
      uids.length +
      "장 → " +
      groups.map((g) => g.length + "장").join(" + ") +
      (!compatible
        ? " · 같은 재편 지점과 오염 등급의 Lot을 선택하세요."
        : !valid
          ? " · 빈 그룹과 Slot 중복 또는 범위를 확인하세요."
          : "");
    const op = split ? "SPLIT" : "MERGE";
    action(
      "planSort",
      op,
      async () => {
        const approval = $("sortEvidence").value.trim();
        if (!approval) return problem(Error("재편 승인 근거를 입력하세요."));
        const args = split
          ? { groups, destinations, map_rev: l.slot_rev, approval }
          : {
              sources: sources.map((x) => x.id),
              destination: destinations[0],
              map_revs: Object.fromEntries(
                sources.map((x) => [
                  x.id,
                  { rev: x.rev, slot_rev: x.slot_rev },
                ]),
              ),
              approval,
            };
        await change(op, l, args);
      },
      !!compatible && valid && !sources.some((x) => x.holds.length),
    );
  }
  $("destinations").oninput = update;
  $("assignment").oninput = update;
  update();
}

function renderSortScan(order, reset) {
  const moving = order.status === "MOVING";
  const remaining = order.destinations
    .flatMap((d) => Object.keys(d.slot_map))
    .filter((uid) => !Object.hasOwn(order.moved, uid));
  const total = remaining.length + Object.keys(order.moved).length;
  $("sortProgress").textContent =
    order.id +
    " · " +
    (total - remaining.length) +
    " / " +
    total +
    "장 이동 · " +
    {
      SOURCE: "원본과 빈 FOUP 대조",
      MOVING: "목적 FOUP으로 이동",
      MISMATCH: "스캔 불일치 · 현재 위치 재대조",
    }[order.status];
  $("moveChoice").hidden = !moving;
  choices("moveUids", [["", "남은 전량"], ...remaining.map((uid) => [uid])]);
  const moved = () =>
    !moving ? [] : $("moveUids").value ? [$("moveUids").value] : remaining;
  const containers = [...values(order.original), ...order.destinations];
  function simulate() {
    const staged = new Set([...Object.keys(order.moved), ...moved()]);
    $("sortInput").value = containers
      .flatMap((c, i) => {
        const lines = Object.entries(c.slot_map)
          .filter(([uid]) => staged.has(uid) === i >= order.sources.length)
          .map(([uid, slot]) => [c.carrier, slot, uid].join(","));
        return lines.length ? lines : [c.carrier];
      })
      .join("\n");
  }
  $("simulateScan").onclick = simulate;
  $("moveUids").onchange = simulate;
  if (reset) {
    $("sortInput").value = "";
    $("moveUids").value = "";
  }
  $("scanWarning").textContent = moving
    ? "확정한 이동은 스캔이 불일치해도 취소할 수 없습니다. 모두 일치하면 새 소속이 확정됩니다."
    : "스캔 내용을 확인한 뒤 대조하세요.";
  const last = order.scans.at(-1);
  if (last && Object.keys(last.diff).length)
    table(
      "sortDiff",
      Object.entries(last.diff).map(([lot, d]) => ({ lot, ...d })),
      ["lot", "expected", "actual"],
    );
  else $("sortDiff").replaceChildren();
  $("confirmSort").textContent = moving
    ? "이동 및 대조"
    : order.status === "SOURCE"
      ? "원본 대조"
      : "재대조";
  action(
    "cancelSort",
    "CANCEL_SORT",
    () => change("CANCEL_SORT", order),
    !Object.keys(order.moved).length,
  );
  action("confirmSort", "SCAN_SORT", async () => {
    const byCarrier = new Map([
      ...Object.entries(order.original).map(([key, c]) => [c.carrier, key]),
      ...order.destinations.map((d) => [d.carrier, d.id]),
    ]);
    const scan = Object.create(null);
    const raw = $("sortInput").value.trim();
    if (!raw)
      return problem(Error("실물 스캔을 입력하거나 모의 스캔을 읽으세요."));
    for (const line of raw.split(/\r?\n/)) {
      const parts = line.split(",").map((x) => x.trim());
      const [carrier, slot, uid] = parts,
        key = byCarrier.get(carrier) || carrier;
      const record = (scan[key] ??= { carrier, slot_map: Object.create(null) });
      if (parts.length === 1) continue;
      if (
        parts.length !== 3 ||
        !uid ||
        Object.hasOwn(record.slot_map, uid) ||
        !Number.isInteger(+slot) ||
        +slot < 1 ||
        +slot > 25
      )
        return problem(Error("FOUP,Slot,UID 형식과 Slot 범위를 확인하세요."));
      record.slot_map[uid] = +slot;
    }
    try {
      await change("SCAN_SORT", order, { moved: moved(), scan });
      if (state.sorts[order.id].status === "DONE") {
        $("lot").value = order.destinations[0].id;
        mes();
        $("notice").textContent =
          "재편 완료 · 각 새 Lot에서 후속 공정 진행을 선택하세요.";
      }
    } catch (error) {
      if (error.message !== "SCAN_MISMATCH") throw error;
      await refresh();
      problem(
        Error("스캔 불일치 · 현재 실물 위치를 확인하고 다시 대조하세요."),
      );
    }
  });
}

function renderScrap(l, r) {
  const pr = l.state === "PR_REVIEW";
  const route = [
    "M07.07",
    "M07.08",
    "M07.01",
    "M07.02",
    "M07.03",
    "M07.04",
    "M07.05",
  ];
  $("scrapPanel").querySelector("summary").textContent = pr
    ? "PR 재작업 검토"
    : "Wafer 폐기 검토";
  $("requestScrap").textContent = pr ? "재작업 요청" : "폐기 요청";
  $("executeScrap").textContent = pr ? "재작업 실행" : "폐기 확정";
  choices(
    "scrapUid",
    l.uids.map((uid) => [
      uid,
      uid + (l.reworked?.[uid] ? " · 재작업 완료" : ""),
    ]),
  );
  $("scrapUid").disabled = !!r;
  if (r) $("scrapUid").value = r.uid;
  $("scrapStatus").textContent = r
    ? [r.id, r.status, r.reason, r.requester, r.evidence, r.approver]
        .filter(Boolean)
        .join(" · ")
    : pr
      ? "UID당 한 번 · 박리 → 세정 → 도포 → 노광 → 현상 → Overlay → CD 검사"
      : "검토 중에는 해당 Lot의 재편과 후속 작업을 중지합니다.";
  const pending = r?.status === "PENDING",
    approved = r?.status === "APPROVED";
  $("scrapLabel").hidden = approved;
  $("requestScrap").hidden = !!r;
  $("approveScrap").hidden = $("rejectScrap").hidden = !pending;
  $("executeScrap").hidden = !approved;
  const target = () => ({ id: $("scrapUid").value, rev: l.rev });
  action(
    "requestScrap",
    "REQUEST_DISPOSITION",
    () =>
      change("REQUEST_DISPOSITION", target(), {
        kind: pr ? "REWORK" : "SCRAP",
        ...(pr ? { route } : {}),
        reason: $("scrapReason").value.trim(),
      }),
    !r && !l.holds.length,
  );
  for (const [id, decision] of [
    ["approveScrap", "APPROVE"],
    ["rejectScrap", "REJECT"],
  ]) {
    action(
      id,
      "APPROVE_DISPOSITION",
      () =>
        change("APPROVE_DISPOSITION", r, {
          decision,
          evidence: $("scrapReason").value.trim(),
        }),
      pending,
    );
  }
  action(
    "executeScrap",
    pr ? "REWORK" : "SCRAP",
    () => {
      if (pr)
        return change("REWORK", target(), { approval: r.id, new_route: route });
      if (confirm(r.uid + " Wafer를 영구 폐기합니다. 진행할까요?"))
        return change("SCRAP", target(), { approval: r.id, uid_set: [r.uid] });
    },
    approved,
  );
}

function renderPvd(a) {
  $("pvdDetail").hidden = master.tools[a.id].group !== "PVD";
  if ($("pvdDetail").hidden) return;
  const cluster = state.jobs[a.job]?.cluster;
  const active = cluster
    ? values(cluster.busy).map((index) => cluster.history[index])
    : [];
  const rows = ["CH1", "CH2", "CH3", "CH4", "VR", "ATM", "LI", "LO", "AL"].map(
    (unit) => {
      const task = active.find(
        (t) => t.unit === unit || t.dst === unit || t.src === unit,
      );
      const uid =
        task?.uid ||
        Object.keys(cluster?.positions || {}).find(
          (u) => cluster.positions[u] === unit,
        );
      return {
        unit,
        uid,
        status:
          a.failed_unit === unit
            ? "장비 " + a.status
            : a.unavailable?.[unit] || task?.op || (uid ? "WAIT" : "IDLE"),
        start_ms: task?.start_ms,
      };
    },
  );
  table("pvdStatus", rows, ["unit", "status", "uid", "start_ms"]);
  const update = () => {
    const scope = $("chamber").value;
    const status = rows.find((row) => row.unit === scope).status;
    action(
      "failUnit",
      "FAIL",
      () => {
        const cause = prompt("고장 원인");
        if (
          cause &&
          (status === "IDLE" ||
            confirm(a.job + " 작업을 중단하고 QA 보류를 설정합니다."))
        )
          return change("FAIL", a, {
            scope,
            cause,
            affected: status === "IDLE" ? [] : [a.job],
          });
      },
      (status === "IDLE" ||
        (a.status === "RUN" && !Object.keys(a.unavailable || {}).length)) &&
        ["RUN", "IDLE"].includes(a.status) &&
        !a.pm.some(([, end]) => end > state.ms),
    );
    action(
      "repairUnit",
      "REPAIR",
      () => {
        const record = prompt("수리 기록");
        if (record)
          return change("REPAIR", a, { unit: scope, repair_record: record });
      },
      status === "DOWN",
    );
    action(
      "qualifyUnit",
      "QUALIFY",
      () => change("QUALIFY", a, { scope, test_result: "PASS" }),
      status === "QUALIFY",
    );
  };
  $("chamber").onchange = update;
  update();
  choices(
    "clusterJob",
    values(state.jobs)
      .filter((j) => j.cluster && j.tool === a.id)
      .map((j) => [j.id]),
  );
  const history = () =>
    table(
      "pvdHistory",
      state.jobs[$("clusterJob").value]?.cluster.history || [],
      ["unit", "op", "uid", "src", "dst", "start_ms", "end_ms"],
    );
  $("clusterJob").onchange = history;
  history();
  if (a.unit_history)
    table("unitHistory", a.unit_history, [
      "ms",
      "actor",
      "op",
      "scope",
      "unit",
      "cause",
      "repair_record",
      "test_result",
    ]);
  else $("unitHistory").replaceChildren();
}

function storage(lot) {
  $("storage").hidden =
    !lot ||
    !["READY", "WAIT_MOVE", "RESERVED", "MOVING", "STORED"].includes(lot.state);
  if ($("storage").hidden) return;
  const m = state.moves[lot.move],
    origin = state.stations[lot.location];
  const options = Object.entries(state.stations)
    .filter(
      ([id, s]) =>
        s.kind === "STOCKER" && s.zone === origin?.zone && id !== lot.location,
    )
    .map(([id, s]) => [id, id + " · " + s.free + "칸 남음"]);
  choices("stocker", options);
  $("custody").textContent =
    lot.carrier +
    " · " +
    (lot.port
      ? lot.location + " #" + lot.port
      : lot.state === "MOVING"
        ? lot.location
        : lot.location + " 입고 대기") +
    (m
      ? " → " +
        m.dest +
        (m.port ? " #" + m.port : "") +
        " · " +
        m.id +
        " · " +
        m.state
      : "");
  const available =
    !m &&
    !lot.holds.length &&
    !lot.transfer &&
    !lot.blocked &&
    options.length > 0;
  $("stocker").disabled = !available;
  action(
    "park",
    "MOVE",
    () =>
      change(
        "MOVE",
        { id: lot.carrier, rev: lot.rev },
        { from: lot.location, to: $("stocker").value, slot_rev: lot.slot_rev },
      ),
    available,
  );
  action(
    "cancelMove",
    "CANCEL_MOVE",
    () => change("CANCEL_MOVE", m, { move_id: m.id }),
    ["WAITING", "RESERVED"].includes(m?.state),
  );
  action(
    "unpark",
    "RESUME_LOT",
    () => change("RESUME_LOT", lot),
    lot.state === "STORED" && !lot.holds.length,
  );
  $("openTransport").onclick = () => {
    if (m?.vehicle) choices("vehicle", [[m.vehicle]]);
    page(4);
    $("transport").scrollIntoView();
  };
}

function section(m) {
  if (!m) return [];
  if (m.section) return m.section;
  return m.guards.find(([, a, b]) => a <= state.ms && state.ms < b)?.[0] || [];
}

function railMap(move) {
  const ctx = $("railMap").getContext("2d");
  const yScale =
    96 /
    Math.max(8, ...values(master.coordinates).map(([, y]) => Math.abs(y - 26)));
  const point = (id) => {
    const [x, y] = master.coordinates[id];
    return [30 + x * 11.5, 136 + (y - 26) * yScale];
  };
  function line(path, color, width) {
    if (!path?.length) return;
    ctx.beginPath();
    for (const id of path) ctx.lineTo(...point(id));
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.stroke();
  }
  ctx.clearRect(0, 0, 1440, 272);
  for (const [id, links] of Object.entries(master.links))
    for (const [dest] of links) line([id, dest], "#bacbd3", 2);
  line(move?.path, "#008576", 6);
  const current = section(move);
  line(current, "#e98a19", 7);
  ctx.textAlign = "center";
  ctx.font = "bold 13px monospace";
  for (const id of Object.keys(master.coordinates)) {
    const [x, y] = point(id),
      station = state.stations[id];
    ctx.beginPath();
    ctx.arc(x, y, station ? 7 : 4, 0, Math.PI * 2);
    ctx.fillStyle = state.blocked_nodes.includes(id)
      ? "#c53b28"
      : current.includes(id)
        ? "#e98a19"
        : station?.free < station?.capacity
          ? "#008576"
          : "#637f90";
    ctx.fill();
    if (station) {
      ctx.fillStyle = "#213948";
      ctx.fillText(id, x, y + (y < 136 ? -14 : 21), 54);
    }
  }
}

function renderTransport(asset) {
  if (asset) {
    const station = state.stations[asset.id];
    table(
      "ports",
      Array.from({ length: station.capacity }, (_, i) => ({
        Port: i + 1,
        state: "FREE",
        ...station.slots[i + 1],
      })),
      ["Port", "state", "lot", "carrier", "move"],
    );
  }
  const vehicles = values(state.vehicles);
  choices(
    "vehicle",
    vehicles.map((v) => [v.id]),
  );
  $("vehicle").onchange = () => {
    $("carRecord").value = "";
    renderTransport(asset);
  };
  const car = state.vehicles[$("vehicle").value],
    m = state.moves[car.active];
  const record = async (op) => {
    const text = $("carRecord").value.trim();
    if (!text) {
      $("carRecord").focus();
      problem(Error("고장 원인 또는 수리 내역을 입력하세요."));
      return;
    }
    await change(
      op,
      car,
      op === "FAIL"
        ? { scope: "OHT", cause: text, affected: m ? [m.id] : [] }
        : { repair_record: text },
    );
    $("carRecord").value = "";
  };
  action("failCar", "FAIL", () => record("FAIL"), car.status === "IDLE");
  action("repairCar", "REPAIR", () => record("REPAIR"), car.status === "DOWN");
  action(
    "qualifyCar",
    "QUALIFY",
    () => change("QUALIFY", car, { scope: "OHT", test_result: "PASS" }),
    car.status === "QUALIFY",
  );
  $("carStatus").textContent =
    car.id +
    " · " +
    (car.status === "IDLE" && m ? "운행 중" : car.status) +
    (m
      ? " · " + m.id + " · " + m.source + " → " + m.dest + " · " + m.state
      : "") +
    (m?.paused_ms != null ? " · 정지 " + m.paused_ms + " ms" : "") +
    (state.blocked_nodes.length
      ? " · 차단 " + state.blocked_nodes.join(", ")
      : "");
  railMap(m);
  table(
    "vehicles",
    vehicles.map((v) => {
      const move = state.moves[v.active];
      return {
        차량: v.id,
        상태:
          v.status !== "IDLE"
            ? v.status
            : move?.paused_ms != null
              ? "차단"
              : move?.state === "MOVING"
                ? "적재"
                : move?.state === "RESERVED"
                  ? "접근"
                  : move
                    ? "복귀"
                    : "대기",
        반송: v.active,
        적재중인FOUP: move?.state === "MOVING" ? move.carrier : null,
        구간: section(move).join(" → ") || "—",
        복귀예정ms: move?.paused_ms == null ? move?.return_ms : null,
      };
    }),
    ["차량", "상태", "반송", "적재중인FOUP", "구간", "복귀예정ms"],
  );
  table("carHistory", car.history || [], [
    "ms",
    "op",
    "actor",
    "cause",
    "affected",
    "repair_record",
    "test_result",
  ]);
  table(
    "stockers",
    Object.entries(state.stations)
      .filter(([, s]) => s.kind === "STOCKER")
      .map(([id, s]) => ({
        Stocker: id,
        구역: s.zone,
        잔여: s.free,
        용량: s.capacity,
        대기: values(state.moves).filter(
          (m) => m.dest === id && m.state === "WAITING",
        ).length,
        보관과예약:
          Object.entries(s.slots)
            .map(
              ([i, d]) =>
                "#" +
                i +
                " " +
                d.carrier +
                (d.state === "RESERVED" ? " (예약)" : ""),
            )
            .join(" · ") || "—",
      })),
    ["Stocker", "구역", "잔여", "용량", "대기", "보관과예약"],
  );
}

function readOptions() {
  const reuse = $("useMode").value === "READ";
  $("readField").hidden = !reuse;
  $("expForm").querySelector("button").textContent = reuse
    ? "관측 연결"
    : "초안 생성";
  $("readSamples").required = reuse;
  if (!reuse) return;
  const selected = new Set(
    Array.from($("readSamples").selectedOptions, (o) => o.value),
  );
  $("readSamples").replaceChildren(
    ...state.publications
      .filter((p) => state.lots[p.lot].plan_rev === $("scope").value)
      .map(
        (p) =>
          new Option(
            p.uid + " · " + p.step + " · " + p.id,
            p.id,
            false,
            selected.has(p.id),
          ),
      ),
  );
}
$("useMode").onchange = $("scope").onchange = readOptions;

function operationButton(box, op, label, fn, enabled = true) {
  const b = node("button", label);
  b.disabled = (op && !can(op)) || !enabled;
  b.onclick = fn;
  box.append(b);
}

function sharing(e) {
  const box = $("sharing");
  box.replaceChildren();
  if (["DRAFT", "SUBMITTED"].includes(e.status)) {
    const candidates = values(state.experiments).filter(
      (other) =>
        other !== e &&
        !other.lot_scope &&
        other.status === "SUBMITTED" &&
        !savedGroups(e).length &&
        !savedGroups(other).length &&
        other.scope === e.scope &&
        other.lots.every((k) => e.lots.includes(k)),
    );
    if (candidates.length) {
      box.append(
        node("h2", "JOINT · 공동 발행할 신청 선택"),
        node(
          "small",
          "참여 신청을 선택한 뒤 주관 실험을 신청하면 함께 배정됩니다. 장비는 양쪽 모두 허용한 범위로 제한됩니다.",
        ),
      );
      for (const other of candidates) {
        const label = node(
          "label",
          " " + other.id + " · " + other.pi + " · " + other.lots.join(", "),
        );
        const input = node("input", "");
        input.type = "checkbox";
        input.value = other.id;
        input.disabled =
          !can("AUTO_ALLOCATE") ||
          (e.status === "DRAFT" && e.pi !== user.actor);
        label.prepend(input);
        box.append(label);
      }
    }
  }
  if (e.lead) {
    operationButton(box, null, "주관 실험 " + e.lead + " 열기", () => {
      $("exp").value = e.lead;
      $("exp").onchange();
    });
  }
  if (e.joint) {
    box.append(node("h2", "공동 발행 · 참여 ENGR 검토"));
    for (const [key, info] of Object.entries(e.joint)) {
      const signed = e.co_approvals[key];
      box.append(
        node(
          "p",
          key +
            " · " +
            info.pi +
            " · " +
            (signed ? "승인 완료" : "승인 대기") +
            " · " +
            info.objective,
        ),
      );
      if (!signed && e.status === "APPROVED")
        operationButton(
          box,
          "CO_APPROVE",
          key + " 공동 승인",
          () =>
            change("CO_APPROVE", e, { participant: key, content_hash: e.hash }),
          info.pi === user.actor,
        );
    }
    box.append(
      node(
        "small",
        "공동 허용 장비 · " +
          Object.entries(e.common_tools)
            .map(([lot, tools]) => lot + " " + tools.join(", "))
            .join(" / "),
      ),
    );
  }
  if (
    ["SUBMITTED", "RESERVED", "ALLOCATED", "APPROVED"].includes(e.status) &&
    can("RETURN")
  )
    operationButton(box, "RETURN", "보완 요청", () => {
      const feedback = prompt("보완 사유");
      if (feedback?.trim()) return change("RETURN", e, { feedback });
    });
  box.hidden = !box.childElementCount;
}

let draftKey = "",
  changes = {};
function instructions(e, lots) {
  const c = e.change,
    owner = e.pi === user.actor;
  const jobs = lots.flatMap((l) => l.jobs.map((k) => state.jobs[k]));
  const rights = (j) => j.owners || [j.experiment];
  const planned = jobs.filter(
    (j) => j.state === "PLANNED" && rights(j).includes(e.id) && !j.lock,
  );
  $("instructions").hidden = false;
  const context = JSON.stringify([run, e.id, e.rev]);
  if (context !== draftKey) {
    changes = {};
    draftKey = context;
    $("revReason").value = "";
    choices("revJob", []);
  }
  $("reviewActions").replaceChildren();
  $("revisionEditor").hidden = !!c || !owner || !planned.length;
  table(
    "jobRights",
    jobs.map((j) => ({ ...j, rights: rights(j).join(", ") })),
    ["id", "state", "rights", "recipe", "tools", "eps", "started_eps", "lock"],
  );
  table(
    "changeHistory",
    (e.history || []).flatMap((h) =>
      h.affected.map((k) => ({
        버전: h.version,
        판정: h.status,
        작업: k,
        이전: h.before[k].eps,
        변경: h.after[k],
        사유: h.reason,
        신청: h.actor,
        승인: h.approval?.actor,
        처리: h.closed_by,
        시각: h.closed_ms,
      })),
    ),
    [
      "버전",
      "판정",
      "작업",
      "이전",
      "변경",
      "사유",
      "신청",
      "승인",
      "처리",
      "시각",
    ],
  );
  const rows = (patch) =>
    table(
      "changes",
      Object.entries(patch).map(([key, v]) => {
        const job = state.jobs[key];
        return {
          작업: key,
          대상: state.lots[job.lot].uids,
          현재EPS: job.eps,
          기존조건: job.recipe,
          기존장비: job.tools,
          변경조건: typeof v === "string" ? v : (v.recipe ?? job.recipe),
          변경장비: v.tools ?? job.tools,
        };
      }),
      [
        "작업",
        "대상",
        "현재EPS",
        "기존조건",
        "기존장비",
        "변경조건",
        "변경장비",
      ],
    );
  if (c) {
    $("reviewState").textContent =
      "v" +
      c.version +
      " · " +
      c.status +
      " · " +
      c.actor +
      " · " +
      c.reason +
      (c.hash ? " · " + c.hash : "");
    rows(c.after);
    const next = {
      DRAFT: [
        "SUBMIT",
        "개정 제출",
        { plan_rev: c.version, split_rev: e.split_rev },
        owner,
      ],
      SUBMITTED: ["AUTO_ALLOCATE", "개정 자동 배정", {}],
      ALLOCATED: [
        "APPROVE",
        "개정 승인",
        { content_hash: c.hash, decision: "APPROVE" },
        owner,
      ],
      APPROVED: [
        "ISSUE",
        "EPS 재발행",
        { approval_ids: [c.hash], expected_revs: c.job_revs },
      ],
      REVIEW: [
        "CONFIRM_CANCEL",
        "부분 취소 확정",
        { approvals: [c.hash], job_revs: c.job_revs },
      ],
    }[c.status];
    const [op, label, args, enabled] = next;
    const box = $("reviewActions");
    operationButton(
      box,
      op,
      label,
      () => {
        if (
          !["ISSUE", "CONFIRM_CANCEL"].includes(op) ||
          confirm(label + " · " + c.affected.join(", "))
        )
          return change(op, e, args);
      },
      enabled,
    );
    operationButton(
      box,
      "CANCEL",
      "요청 철회",
      () => change("CANCEL", e, { scope: "ALL" }),
      owner,
    );
    operationButton(
      box,
      "RETURN",
      "변경 반려",
      () => {
        const feedback = prompt("반려 사유");
        if (feedback?.trim()) return change("RETURN", e, { feedback });
      },
      can("RETURN"),
    );
    return;
  }
  $("reviewState").textContent =
    (e.execution || "") + " · 미착수 " + planned.length + "건";
  $("changes").replaceChildren();
  if (!planned.length || !owner) return;
  choices(
    "revJob",
    planned.map((j) => [j.id]),
  );
  function select() {
    const j = state.jobs[$("revJob").value],
      step = master.steps[j.step],
      shared = rights(j).length > 1;
    const variants = values(master.variants)
      .filter((v) => v.step === j.step)
      .map((v) => [v.id, conditionName(v)]);
    choices("revRecipe", [[step.recipe, "기본 · " + step.recipe], ...variants]);
    $("revRecipe").value = j.recipe;
    choices("revTool", [
      ["", "전체 적격 장비"],
      ...step.choices.split("|").map((id) => [id]),
    ]);
    $("revTool").value = j.tools.length === 1 ? j.tools[0] : "";
    $("revRecipe").disabled = shared || !!j.arm;
    $("revTool").disabled = shared;
    const chain = state.lots[j.lot].jobs;
    const keys = shared ? [j.id] : chain.slice(chain.indexOf(j.id));
    const impact = Object.fromEntries(
      keys.map((k) => [k, shared ? "DETACH" : "CANCEL"]),
    );
    $("cancelImpact").textContent = shared
      ? "부분 취소 시 이 실험의 연결만 해제합니다. 공동 작업은 유지됩니다."
      : "부분 취소 시 선택 작업부터 같은 Lot의 마지막 공정까지 " +
        keys.length +
        "건이 중단됩니다.";
    action(
      "requestCancel",
      "REQUEST_CANCEL",
      () => {
        const reason = $("revReason").value.trim();
        if (!reason) return problem(Error("취소 사유를 입력하세요."));
        if (confirm($("cancelImpact").textContent))
          return change(
            "REQUEST_CANCEL",
            e,
            { jobs: keys, impact },
            false,
            reason,
          );
      },
      keys.every(
        (k) =>
          planned.includes(state.jobs[k]) &&
          (shared || rights(state.jobs[k]).length === 1),
      ),
    );
    $("addDiff").disabled = shared;
    $("addDiff").onclick = () => {
      const tools = $("revTool").value
        ? [$("revTool").value]
        : step.choices.split("|");
      const recipe = $("revRecipe").value;
      if (
        recipe === j.recipe &&
        JSON.stringify(tools) === JSON.stringify(j.tools)
      )
        delete changes[j.id];
      else changes[j.id] = { recipe, tools };
      renderDiff();
    };
  }
  function renderDiff() {
    rows(changes);
    action(
      "revise",
      "REVISE",
      () => {
        const reason = $("revReason").value.trim();
        if (!reason) return problem(Error("변경 사유를 입력하세요."));
        return change("REVISE", e, {
          reason,
          affected: Object.keys(changes),
          patch: changes,
        });
      },
      Object.keys(changes).length > 0,
    );
  }
  $("clearDiff").onclick = () => {
    changes = {};
    renderDiff();
  };
  $("revJob").onchange = select;
  select();
  renderDiff();
}

function matchesBin(row) {
  return !$("binFilter").value || row.bin === $("binFilter").value;
}
function applyBin() {
  if (!records[selected] || !matchesBin(records[selected]))
    selected = records.findIndex(matchesBin);
  plot();
}
$("binFilter").onchange = () => {
  $("raw").replaceChildren();
  applyBin();
  renderRaw();
};

$("traceDie").onclick = () => {
  const r = records[selected];
  if (!r) return;
  const job = state.jobs[r.job],
    eps = state.eps[r.eps];
  const exp = eps && state.experiments[eps.issue];
  const version = exp?.history?.find(
    (c) => c.status === "ISSUED" && c.hash === eps.hash,
  );
  const measured = r.measured_ms;
  $("traceSource").textContent = [
    r.uid,
    "(" + r.die_x + ", " + r.die_y + ")",
    r.bin,
    r.eps || r.recipe,
  ].join(" · ");
  function detail(execution) {
    $("traceTitle").textContent = execution
      ? "가공 당시 실행본"
      : "선택한 Die의 관측 상세";
    const fields = execution
      ? [
          ["Lot", r.lot],
          ["실제 작업", r.job],
          ["적용 EPS", r.eps || "기본 제조"],
          [
            "Lot 실험 이력",
            r.trial_eps?.map((k, i) => [
              k,
              r.trial_jobs[i],
              state.eps[k].recipe,
              state.experiments[state.eps[k].issue].approval.actor,
            ]),
          ],
          ["이전 EPS", eps?.previous],
          ["발행 시각", eps && eps.issued_ms + " ms"],
          ["발행자", version?.closed_by || exp?.issuer],
          ["승인 ENGR", version?.approval?.actor || exp?.approval?.actor],
          ["승인 해시", eps?.hash],
          ["장비", r.tool],
          ["Recipe", r.recipe],
          ["조건", eps?.params || job?.params],
          [
            "투입 시각",
            job && job.start_ms <= measured ? job.start_ms + " ms" : null,
          ],
          ["Slot", job?.slot_map?.[r.uid]],
          ["모델", r.model],
        ]
      : [
          ["관측 ID", r.obs_id],
          ["시도", r.attempt],
          ["실험", r.experiments || r.experiment],
          ["측정 시각", r.measured_ms + " ms"],
          ["공개 시각", r.published_ms + " ms"],
          ["판정 사유", r.reasons.join(", ") || "통과"],
          ["Vth (V)", r.vth_V],
          ["SS (mV/dec)", r.ss_mVdec],
          ["Ion (µA)", r.ion_uA],
          ["Ioff (pA)", r.ioff_pA],
          ["Ig (pA)", r.ig_pA],
        ];
    $("traceFacts").replaceChildren();
    for (const [label, v] of fields) {
      if (v == null) continue;
      $("traceFacts").append(
        node("dt", label),
        node("dd", typeof v === "object" ? JSON.stringify(v) : v),
      );
    }
    $("traceNext").textContent = execution ? "관측으로 복귀" : "실행본 보기";
    $("traceNext").onclick = () => detail(!execution);
  }
  detail(false);
  $("trace").showModal();
};
$("traceReturn").onclick = () => $("trace").close();

let editorBase = null;
function splitConditions(box) {
  return Object.fromEntries(
    (box.conditions || [])
      .filter((el) => el.value)
      .map((el) => [el.dataset.step, el.value]),
  );
}
function readDraft() {
  const checked = [...$("targets").querySelectorAll("input:checked")];
  return {
    variant: $("variant").value,
    plan: planVisits.read(),
    groups: storedGroups(),
    criteria: $("criteria").value,
    restriction: $("restriction").value,
    targets: checked.map((el) => ({
      lot: el.value,
      conditions: splitConditions(el),
      choice: el.arm?.value || el.gas?.value || "",
    })),
  };
}
function savedDraft(exp) {
  const restriction = exp.rows.find((r) => !r.recipe)?.tools;
  return {
    variant: values(exp.patch)[0] || "",
    plan: storedPlan(exp),
    groups: savedGroups(exp),
    criteria: exp.criteria ?? "전체 대상 측정",
    restriction: restriction?.length === 1 ? restriction[0] : "",
    targets: exp.rows.map((r) => ({
      lot: r.lot,
      conditions: r.conditions || {},
      choice:
        r.recipe || (state.lots[r.lot]?.snapshot?.prior ? r.group_id : ""),
    })),
  };
}
function fillDraft(draft) {
  planVisits.load(draft.plan);
  for (const id of ["variant", "criteria", "restriction"])
    $(id).value = draft[id];
  for (const el of $("targets").querySelectorAll("input")) {
    const row = draft.targets.find((r) => r.lot === el.value);
    el.checked = !!row;
    if (row && el.arm) el.arm.value = row.choice;
    if (row && el.gas) el.gas.value = row.choice;
    for (const sel of el.conditions || [])
      sel.value = row?.conditions?.[sel.dataset.step] || "";
  }
  renderGroups(storedPlan(editorBase).flow, draft.groups);
}
async function reviewConflict(base, local) {
  const source = run,
    latest = await api("runs/" + encodeURIComponent(run));
  if (run !== source || $("exp").value !== base.id || tab !== 2) return;
  const remote = latest.experiments[base.id];
  if (!remote)
    return problem(
      Error("삭제된 실험입니다. 입력은 기존 화면에 남아 있습니다."),
    );
  const before = savedDraft(base),
    after = savedDraft(remote);
  const fields = $("diffFields");
  fields.replaceChildren();
  $("conflictStatus").textContent =
    base.id +
    " · rev " +
    base.rev +
    " → " +
    remote.rev +
    " · " +
    remote.status +
    " · 신청과 저장을 중단했습니다.";
  const display = (v) =>
    v?.flow
      ? JSON.stringify(v)
      : Array.isArray(v)
        ? v
            .map((r) =>
              [
                r.lot,
                r.destination && JSON.stringify(r),
                r.choice,
                ...values(r.conditions || {}),
              ]
                .filter(Boolean)
                .join(" · "),
            )
            .join(", ") || "없음"
        : v || "기본값";
  for (const [key, label] of Object.entries({
    variant: "Recipe",
    plan: "공정 경로와 중단",
    groups: "Wafer 편성",
    restriction: "최종 장비",
    targets: "대상 Lot과 조건",
    criteria: "평가 기준",
  })) {
    const line = node("div", ""),
      control = node("label", " " + label + " · 내 입력 유지"),
      box = node("input", "");
    box.type = "checkbox";
    box.value = key;
    box.checked = JSON.stringify(local[key]) !== JSON.stringify(before[key]);
    box.disabled = remote.status !== "DRAFT";
    control.prepend(box);
    line.append(
      control,
      node("p", "이전  " + display(before[key])),
      node("p", "최신  " + display(after[key])),
      node("p", "내 입력  " + display(local[key])),
    );
    if (JSON.stringify(before[key]) !== JSON.stringify(after[key]))
      line.className = "changed";
    fields.append(line);
  }
  $("resolveDraft").textContent =
    remote.status === "DRAFT" ? "선택한 입력으로 재검토" : "최신 상태 보기";
  $("resolveDraft").onclick = async () => {
    const chosen = { ...after };
    for (const b of fields.querySelectorAll("input:checked"))
      chosen[b.value] = local[b.value];
    const snap = await api("runs/" + encodeURIComponent(source));
    if (run !== source) return;
    if (snap.experiments[base.id]?.rev !== remote.rev)
      return reviewConflict(base, local);
    editorBase = null;
    $("conflict").close();
    $("targets").replaceChildren();
    await refresh();
    if (run !== source || $("exp").value !== base.id) return;
    if (editorBase?.rev === remote.rev) {
      fillDraft(chosen);
      $("notice").dataset.kind = "";
      $("notice").textContent =
        "최신 개정으로 다시 검토 중입니다. 변경된 Plan과 Split을 저장한 뒤 신청하세요.";
    }
  };
  $("keepDraft").onclick = () => $("conflict").close();
  if (!$("conflict").open) $("conflict").showModal();
}

let yieldRequest = 0;
function clearYield() {
  yieldRequest++;
  $("downloadYield").disabled = true;
  $("yieldInfo").textContent = "";
  $("yieldRows").replaceChildren();
  $("reasonChart").replaceChildren();
  $("sourceLabel").hidden = ["lot", "uid"].includes($("yieldBy").value);
}
for (const id of ["yieldBy", "sourceStep", "yieldMetric"])
  $(id).onchange = clearYield;
for (const id of ["filterLot", "filterUid", "asof"]) $(id).oninput = clearYield;
$("compareYield").onclick = async () => {
  clearYield();
  const ticket = yieldRequest,
    scope = run,
    filters = filter();
  const params = new URLSearchParams({
    group_by: $("yieldBy").value,
    source_step: $("sourceStep").value,
    metric: $("yieldMetric").value,
  });
  $("yieldInfo").textContent = "공개한 Die 기록을 집계하고 있습니다.";
  const report = await query("yield?" + params + filters);
  if (run !== scope || filters !== filter() || ticket !== yieldRequest) return;
  $("yieldInfo").textContent =
    report.as_of_ms +
    " ms · " +
    report.items.length +
    "그룹 · " +
    $("yieldMetric").selectedOptions[0].text +
    " · 미기록은 해당 방문이나 EPS 실적이 없는 경우입니다.";
  const fmt = (n) => (n == null ? "—" : Number(n.toPrecision(6)));
  const rows = report.items.map((r) => ({
    그룹: r.group ?? "미기록",
    Wafer: r.wafers,
    PASS: r.bins.PASS || 0,
    FAIL: r.bins.FAIL || 0,
    HOLD: r.bins.HOLD || 0,
    수율: r.valid ? (r.yield_ratio * 100).toFixed(2) + "%" : "—",
    표본: r.n,
    한계미만: r.below_limit,
    결측: r.missing,
    평균: fmt(r.mean),
    표본표준편차: fmt(r.sd),
    P05: fmt(r.p05),
    중앙값: fmt(r.median),
    P95: fmt(r.p95),
    판정사유:
      Object.entries(r.reasons)
        .map(([k, n]) => k + " " + n)
        .join(" · ") || "—",
  }));
  table("yieldRows", rows, rows.length ? Object.keys(rows[0]) : []);
  const causes = new Map();
  for (const item of report.items)
    for (const [reason, n] of Object.entries(item.reasons))
      causes.set(reason, (causes.get(reason) || 0) + n);
  const max = Math.max(1, ...causes.values());
  for (const [reason, n] of [...causes].sort((a, b) => b[1] - a[1])) {
    const row = node("label", reason),
      meter = node("meter", "");
    meter.max = max;
    meter.value = n;
    row.append(meter, node("b", n.toLocaleString() + "건"));
    $("reasonChart").append(row);
  }
  $("downloadYield").disabled = false;
  $("downloadYield").onclick = () => {
    const payload = {
      run: scope,
      master_rev: state.master_rev,
      filters: Object.fromEntries(new URLSearchParams(filters)),
      ...report,
    };
    const link = node("a", "");
    link.href = URL.createObjectURL(
      new Blob([JSON.stringify(payload, null, 2)], {
        type: "application/json",
      }),
    );
    link.download = scope + "-yield.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };
};
