"use strict";

const intakeView = (() => {
  const names = {
    SCHEDULED: "시각 대기",
    READY: "투입 준비",
    WIP: "재공 상한 도달",
    EPS_REQUIRED: "실험 승인·EPS 발행 대기",
    EPS_REVIEW: "실험 변경 검토 필요",
    SORT_CONFLICT: "자동 분할 제외 후 다시 예약",
    SCOPE_CHANGED: "신청 변경 · 확인 후 다시 예약",
    PREREQUISITE: "선행 상태 필요",
    LOCKED: "작업 잠금",
    HOLD: "보류",
    PAUSED: "일시정지",
    DONE: "완료",
    STOPPED: "종료",
    MODEL_DOMAIN: "선행 상태 계산 오류",
    TIME_LIMIT: "가상 시각 한계",
    NEW: "신규 투입",
    BOOKED: "예약 투입",
    STOP: "정기 투입 종료",
    PAUSE: "일시정지",
    RESUME: "재개",
    CANCEL: "예약 취소",
    REMOVED: "수동 투입·재편으로 예약 해제",
  };
  const panel = $("inPanel"),
    tabs = [...$("inTabs").children];
  const editable = () => can("SET_INTAKE") && state.status !== "CLOSED";
  const minutes = (v) => Math.round(Number(v) * 60000);
  let sending = false,
    signature,
    selected = new Set(),
    pageKey,
    capBase;
  const text = (id, value) => ($(id).textContent = value);
  function notice(message, bad = false) {
    text("inMsg", message);
    $("inMsg").classList.toggle("bad", bad);
  }
  function tab(key) {
    pageKey = key;
    for (const btn of tabs) {
      $(btn.dataset.intab).hidden = btn.dataset.intab !== key;
      btn.setAttribute("aria-pressed", btn.dataset.intab === key);
    }
    render();
  }
  tabs.forEach((btn) => (btn.onclick = () => tab(btn.dataset.intab)));
  function open(lot) {
    signature = null;
    selected = new Set(lot ? [lot] : []);
    capBase = state.intake.max_wip;
    $("inCap").value = capBase;
    $("inBooking").reset();
    $("inStart").reset();
    $("inWhen").onchange();
    for (const opt of $("inRoute").options)
      opt.disabled = opt.value !== "FULL" && !can("IMPORT_STATE");
    notice("");
    panel.showModal();
    tab(lot ? "inExisting" : "inNew");
    panel.scrollTop = 0;
  }
  $("inOpen").onclick = $("inOverview").onclick = () => open();
  $("inBookOne").onclick = () => open($("lot").value);
  $("inClose").onclick = () => panel.close();
  $("inRefresh").onclick = () => refresh();
  async function submit(op, args, success) {
    if (sending || !editable()) return false;
    sending = true;
    const scope = run;
    notice("처리 중…");
    try {
      await change(op, { id: scope, rev: state.intake.rev }, args);
      if (run !== scope) return false;
      notice(success);
      return true;
    } catch (e) {
      if (run !== scope) return false;
      notice(
        {
          INVALID_PLAN:
            "경로, Wafer 수, 최초·총 투입 수량과 자동 분할 조건을 확인하세요.",
          INVALID_WINDOW: "예약 시각이 현재보다 이르거나 범위를 벗어났습니다.",
          ALREADY_BOOKED: "이미 예약된 Lot이 있습니다.",
          MISSING_TOOL: "경로에 사용할 수 없는 장비가 있습니다.",
          PLAN_ACTIVE: "먼저 기존 정기 투입을 종료하세요.",
          FIELD: "ID와 정수 입력값을 확인하세요.",
          PHASE: "Lot 또는 일정 상태가 변경됐습니다.",
        }[e.code || e.message] || e.message,
        true,
      );
      await refresh();
      return false;
    } finally {
      sending = false;
    }
  }
  const control = (action, message, extra = {}) =>
    submit("CONTROL_INTAKE", { action, ...extra }, message);
  $("inPause").onclick = () =>
    state.intake.paused
      ? control("RESUME", "자동 투입을 재개했습니다.")
      : control(
          "PAUSE",
          "자동 투입을 일시정지했습니다. 진행 중인 작업은 계속됩니다.",
        );
  $("inStop").onclick = () =>
    control(
      "STOP",
      "신규 Lot 정기 투입을 종료했습니다. 기존 Lot 예약은 유지됩니다.",
    );
  $("inWipForm").onsubmit = async (e) => {
    e.preventDefault();
    if (
      await submit(
        "SET_INTAKE",
        { max_wip: +$("inCap").value },
        "재공 상한을 변경했습니다.",
      )
    )
      capBase = state.intake.max_wip;
  };
  function preview() {
    const profile = $("inRoute").value,
      qty = +$("inQty").value;
    const split = profile === "FULL" && qty > 21;
    $("inSplitBox").hidden = !split;
    $("inLimit").disabled = $("inUnlimited").checked;
    text(
      "inRouteHint",
      profile !== "FULL"
        ? "모듈 시작 시 ENGR 권한으로 F08 선행 상태를 자동 계산합니다."
        : split && !$("inSplit").checked
          ? "22장 이상은 M19에서 수동 분할이 필요할 수 있습니다."
          : "Lot ID와 FOUP, Wafer UID를 자동 생성합니다. 기존 식별자는 건너뜁니다.",
    );
    const initial = +$("inInitial").value,
      period = +$("inPeriod").value;
    const first =
      minutes($("inDelay").value) + (initial ? 0 : minutes(period * 60));
    text(
      "inPreview",
      "첫 투입 " +
        (first ? spanText(first) + " 후" : "다음 가상 시점") +
        " · " +
        (initial || $("inBatch").value) +
        " Lot / 이후 " +
        period +
        "시간마다 " +
        $("inBatch").value +
        " Lot · " +
        ($("inUnlimited").checked
          ? "무제한"
          : "총 " + (qty * +$("inLimit").value).toLocaleString() + "장"),
    );
  }
  $("inStart").oninput = preview;
  $("inStart").onsubmit = async (e) => {
    e.preventDefault();
    const plan = {
      prefix: $("inPrefix").value.trim(),
      plan_rev: $("inRoute").value,
      qty: +$("inQty").value,
      initial: +$("inInitial").value,
      batch: +$("inBatch").value,
      period_ms: minutes(+$("inPeriod").value * 60),
      limit: $("inUnlimited").checked ? null : +$("inLimit").value,
      auto_split: !$("inSplitBox").hidden && $("inSplit").checked,
    };
    if (!$("inWipForm").reportValidity()) return;
    if (plan.limit !== null && plan.limit < plan.initial)
      return notice("총수는 최초 투입 수량 이상이어야 합니다.", true);
    if (
      await submit(
        "SET_INTAKE",
        {
          max_wip: +$("inCap").value,
          plan,
          delay_ms: minutes($("inDelay").value),
        },
        "정기 투입을 등록했습니다.",
      )
    )
      capBase = state.intake.max_wip;
  };
  $("inWhen").onchange = () => {
    const exact = $("inWhen").value === "at_ms";
    text("inTimeLabel", exact ? "가상 시각 (ms)" : "투입까지 (분)");
    $("inTime").step = exact ? "1" : "any";
    $("inTime").value = exact ? state.ms + 3600000 : 0;
  };
  function candidates(cfg) {
    const booked = new Set(cfg.bookings.map((b) => b.lot));
    const available = values(state.lots).filter(
      (l) => l.state === "CREATED" && !l.sorting && !booked.has(l.id),
    );
    const labels = available.map((l) => {
      const ids = values(state.experiments)
        .filter(
          (e) =>
            (e.lots.includes(l.id) || e.issued_lots?.includes(l.id)) &&
            !["CANCELLED", "REFERENCED"].includes(e.status),
        )
        .map((e) => e.id);
      return [l.id, l.plan_rev, l.qty, ids, l.holds.length, !!l.snapshot];
    });
    const key = JSON.stringify(labels);
    if (key !== signature) {
      signature = key;
      selected = new Set(
        available.filter((l) => selected.has(l.id)).map((l) => l.id),
      );
      $("inCandidates").replaceChildren(
        ...labels.map(([id, route, n, ids, holds, snap]) => {
          const lab = node("label", ""),
            c = node("input", "");
          c.type = "checkbox";
          c.value = id;
          c.checked = selected.has(id);
          c.onchange = () => {
            if (c.checked) selected.add(id);
            else selected.delete(id);
            count();
          };
          lab.append(
            c,
            node("b", id),
            node(
              "small",
              [
                route,
                n + "장",
                ...ids,
                holds ? "보류" : "",
                route !== "FULL" && !snap ? "선행 상태 필요" : "",
              ]
                .filter(Boolean)
                .join(" · "),
            ),
          );
          return lab;
        }),
      );
      if (!labels.length)
        text("inCandidates", "예약할 수 있는 입고 대기 Lot이 없습니다.");
      $("inFind").oninput();
    }
    count();
  }
  function count() {
    text("inReserve", "선택 " + selected.size + " Lot 예약");
    $("inReserve").disabled = !editable() || !selected.size;
  }
  $("inFind").oninput = () => {
    const q = $("inFind").value.trim().toLowerCase();
    for (const l of $("inCandidates").children)
      l.hidden = !l.textContent.toLowerCase().includes(q);
  };
  $("inBooking").onsubmit = async (e) => {
    e.preventDefault();
    const key = $("inWhen").value,
      v = +$("inTime").value;
    const lots = [...selected].map((id) => {
      const l = state.lots[id];
      const exp = values(state.experiments).some(
        (e) =>
          (e.lots.includes(id) || e.issued_lots?.includes(id)) &&
          !["CANCELLED", "REFERENCED"].includes(e.status),
      );
      return {
        id,
        rev: l.rev,
        auto_split:
          $("inBookSplit").checked &&
          !exp &&
          l.plan_rev === "FULL" &&
          l.qty > 21,
        handoff: l.steps.includes("M22.01") ? $("inHandoff").value : "AUTO",
      };
    });
    await submit(
      "BOOK_INTAKE",
      { lots, [key]: key === "at_ms" ? v : minutes(v) },
      lots.length + "개 Lot을 예약했습니다.",
    );
  };
  function reservations(cfg) {
    candidates(cfg);
    const rows = cfg.bookings.map((b) => ({
      Lot: b.lot,
      예정: fabStamp(b.due_ms),
      상태: names[b.wait],
      실험: b.experiments.join(", ") || "—",
      인계: b.handoff,
      "M19 분할": b.auto_split ? "승인" : "—",
      예약자: b.actor,
      관리: "",
    }));
    table("inQueue", rows, Object.keys(rows[0] || {}), "intake");
    $("inQueue")
      .querySelectorAll("tbody tr")
      .forEach((tr, i) => {
        const lot = rows[i].Lot;
        const b = draftButton("예약 취소", () =>
          control("CANCEL", lot + " 예약을 취소했습니다.", { lot }),
        );
        b.disabled = !editable();
        tr.lastElementChild.append(b);
      });
  }
  function render() {
    const cfg = state.intake,
      p = cfg.plan,
      active = p?.status === "ACTIVE";
    const next = [...cfg.bookings, ...(active ? [p] : [])].sort(
      (a, b) => a.due_ms - b.due_ms,
    )[0];
    const summary = [
      cfg.paused ? "일시정지" : cfg.active ? "사용 중" : "꺼짐",
      "재공 " + cfg.wip + " / " + cfg.max_wip + " Lot",
      "예약 " + cfg.bookings.length + "건",
    ];
    if (next)
      summary.push(
        "가장 이른 예정 " + fabStamp(next.due_ms) + " · " + names[next.wait],
      );
    text("inSummary", "자동 투입 · " + summary.join(" · "));
    $("inSummary").hidden = !cfg.active && !cfg.paused;
    if (!panel.open) return;
    if (
      +$("inCap").value === capBase &&
      document.activeElement !== $("inCap")
    ) {
      capBase = cfg.max_wip;
      $("inCap").value = capBase;
    }
    text(
      "inContext",
      run +
        " · " +
        fabStamp(state.ms) +
        " · " +
        (state.status === "AUTO"
          ? "운전 중"
          : state.status === "CLOSED"
            ? "운전 종료"
            : "운전 정지"),
    );
    facts("inFacts", [
      ["자동 투입", summary[0]],
      ["재공 / 상한", cfg.wip + " / " + cfg.max_wip],
      ["정기 투입 실적", p ? p.released + " / " + (p.limit ?? "∞") : "—"],
      ["예약 대기", cfg.bookings.length + " Lot"],
      ["가장 이른 예정", next ? fabStamp(next.due_ms) : "—"],
    ]);
    text("inPause", cfg.paused ? "투입 재개" : "투입 일시정지");
    $("inPause").disabled = !editable() || (!cfg.active && !cfg.paused);
    for (const id of ["inStop", "inSubmit", "inSetCap"])
      $(id).disabled = !editable();
    $("inStart").hidden = active;
    $("inPlan").hidden = !p;
    $("inStop").hidden = !active;
    if (p) {
      text(
        "inPlanTitle",
        p.prefix + " · " + p.plan_rev + " · " + p.qty + "장 / Lot",
      );
      text(
        "inPlanInfo",
        "최초 " +
          p.initial +
          " Lot · " +
          spanText(p.period_ms) +
          "마다 " +
          p.batch +
          " Lot · " +
          (p.limit === null ? "무제한" : "총 " + p.limit + " Lot") +
          (p.auto_split ? " · M19 자동 분할" : "") +
          " · " +
          p.actor,
      );
      text(
        "inNext",
        active
          ? names[p.wait] +
              " · " +
              fabStamp(p.due_ms) +
              " 예정 · 이번 회차 잔여 " +
              p.remaining +
              " Lot"
          : names[p.status],
      );
    }
    if (pageKey === "inNew" && !active) preview();
    if (pageKey === "inExisting") reservations(cfg);
    if (pageKey === "inLog") {
      const rows = cfg.history
        .slice()
        .reverse()
        .map((h) => ({
          시각: fabStamp(h.ms),
          처리: names[h.kind],
          Lot: h.lot,
          예정: fabStamp(h.due_ms),
          담당: h.actor,
        }));
      table("inHistory", rows, Object.keys(rows[0] || {}), "intake");
    }
    text(
      "inFoot",
      [
        !editable()
          ? "조회 전용 · 등록과 변경은 운전 종료 전 OP 권한이 필요합니다."
          : "",
        cfg.paused
          ? "자동 투입이 일시정지 상태입니다. 투입 재개를 누르세요."
          : "",
        state.status === "PAUSED"
          ? "가상 시계가 멈춰 있습니다. 창을 닫고 재생 또는 한 시점 진행을 누르세요."
          : "",
        "투입 지연 시 해당 회차를 마친 시각부터 다음 간격을 계산합니다.",
      ]
        .filter(Boolean)
        .join(" "),
    );
  }
  return { render };
})();
