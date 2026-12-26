"use strict";

const realismView = (() => {
  const percent = (n) => (n == null ? "—" : n.toFixed(4) + "%");
  const names = {
    NONE: "없음",
    MEASUREMENT: "계측 실패",
    PARTICLE: "Particle 증가",
    TEMPERATURE: "온도 편차",
  };
  function eventHelp() {
    const type = $("tmEvent").value,
      input = $("tmMagnitude");
    input.disabled = ["NONE", "MEASUREMENT"].includes(type);
    $("tmMagnitudeLabel").hidden = input.disabled;
    input.required = !input.disabled;
    input.min = type === "PARTICLE" ? 0.01 : -10;
    input.max = type === "PARTICLE" ? 100 : 10;
    $("tmUnit").textContent =
      type === "PARTICLE" ? "Die당 추가 입자 확률 (%)" : "온도 편차 (°C)";
    $("tmChance").disabled = type === "NONE";
    $("tmHelp").textContent = {
      NONE: "기존 작업에는 적용되지 않습니다. 변경 전후의 이력은 아래 표에서 확인하세요.",
      MEASUREMENT:
        "일반 Inline 계측 Step에서 수치 판독에 실패하면 해당 장비에서 보류합니다. MES에서 재측정 후 QA 검토가 필요합니다.",
      PARTICLE:
        "물성 계산 공정에서 발생한 입자에 노출된 Die는 M23의 Ioff가 증가합니다. 실제 입자 통계로 보정하지 않은 가상 조건입니다.",
      TEMPERATURE:
        "M05.02 Gate 산화, M10.01 활성화, M21.01 최종 열처리에만 적용합니다. 0을 제외한 ±10°C 이내로 설정하세요.",
    }[type];
  }
  $("tmEvent").onchange = () => {
    $("tmMagnitude").value = $("tmEvent").value === "PARTICLE" ? 1 : 3;
    if (+$("tmChance").value === 0) $("tmChance").value = 100;
    eventHelp();
  };
  function current(a) {
    const r = a.realism;
    return r?.enabled
      ? r.offset + r.drift_pct * Math.min(1, a.age / a.auto_pm.limit_wafers)
      : null;
  }
  function equipment(a) {
    const cfg = a.realism || {},
      form = $("toolModelForm");
    const key = JSON.stringify([run, a.id, cfg]);
    if (form.dataset.context !== key) {
      form.dataset.context = key;
      $("tmEnabled").value = cfg.enabled ? "1" : "0";
      $("tmBias").value = cfg.bias_pct ?? "";
      $("tmDrift").value = cfg.drift_pct ?? 0.5;
      $("tmMtbf").value = cfg.mtbf_h ?? 0;
      $("tmMttr").value = cfg.mttr_min ?? 30;
      $("tmReview").value = cfg.review ? "1" : "0";
      $("tmEvent").value = cfg.event ?? "NONE";
      $("tmChance").value = cfg.chance_pct ?? 0;
      $("tmMagnitude").value = cfg.magnitude ?? 0;
      $("tmScope").value = "one";
      eventHelp();
    }
    $("tmSave").disabled = !can("SET_TOOL_MODEL") || state.status === "CLOSED";
    $("toolModelState").textContent =
      a.id +
      " · " +
      (cfg.enabled
        ? "고유 편차 " +
          percent(cfg.offset) +
          " · 누적 " +
          a.age +
          "장 · 현재 합산 " +
          percent(current(a))
        : "모델 사용 안 함") +
      (a.auto_repair
        ? " · 자동 수리 완료 예정 " + fabStamp(a.auto_repair.due_ms)
        : "");
    form.onsubmit = (e) => {
      e.preventDefault();
      if ($("tmSave").disabled) return;
      const settings = {
        enabled: $("tmEnabled").value === "1",
        bias_pct: $("tmBias").value === "" ? null : +$("tmBias").value,
        drift_pct: +$("tmDrift").value,
        mtbf_h: +$("tmMtbf").value,
        mttr_min: +$("tmMttr").value,
        review: $("tmReview").value === "1",
        event: $("tmEvent").value,
        chance_pct: $("tmChance").disabled ? 0 : +$("tmChance").value,
        magnitude: $("tmMagnitude").disabled ? 0 : +$("tmMagnitude").value,
      };
      if (settings.event === "TEMPERATURE" && !settings.magnitude)
        return problem(Error("0 이외의 온도 편차를 입력하세요."));
      const args = { settings };
      if ($("tmScope").value === "all") {
        if (!confirm("현재 Run의 모든 장비에 이 설정을 적용할까요?")) return;
        args.fleet_rev = state.rev;
      }
      return change("SET_TOOL_MODEL", a, args);
    };
    if (!$("toolModel").open) return;
    const fleet = values(state.equipment).map((t) => ({
      장비: t.id,
      상태: t.status,
      모델: t.realism?.enabled ? "사용" : "끔",
      누적: t.age,
      고유: percent(t.realism?.enabled ? t.realism.offset : null),
      합산: percent(current(t)),
      이상: names[t.realism?.event] || "—",
      확률고장: (t.service || []).filter(
        (x) => x.op === "FAIL" && x.actor === "SYSTEM",
      ).length,
      "복구 예정": fabStamp(t.auto_repair?.due_ms),
    }));
    table("tmFleet", fleet, Object.keys(fleet[0]));
    const visits = values(state.jobs)
      .filter((j) => j.tool === a.id && j.tool_effect)
      .sort((x, y) => y.start_ms - x.start_ms)
      .map((j) => {
        const offsets = values(j.wafer_offsets || {});
        return {
          작업: j.id,
          시작: fabStamp(j.start_ms),
          상태: j.state,
          장수: offsets.length,
          시작누적: j.age,
          고유: percent(j.tool_effect.bias_pct),
          최소편차: offsets.length ? percent(Math.min(...offsets)) : "—",
          최대편차: offsets.length ? percent(Math.max(...offsets)) : "—",
          이상: names[j.tool_effect.event],
          크기:
            j.tool_effect.event === "PARTICLE"
              ? j.tool_effect.magnitude + "%"
              : j.tool_effect.event === "TEMPERATURE"
                ? j.tool_effect.magnitude + " °C"
                : "—",
          중단: j.interruptions?.length || 0,
        };
      });
    table("tmVisits", visits, Object.keys(visits[0] || {}), a.id);
  }
  $("toolModel").ontoggle = () => {
    if ($("toolModel").open && state?.equipment[$("tool").value])
      equipment(state.equipment[$("tool").value]);
  };
  function lot(l) {
    const r = l?.inline_review;
    $("irPanel").hidden = !r && !l?.inline_retries?.length;
    $("irActions").hidden = !r;
    if (l?.inline_retries?.length || r) {
      const history = (l.inline_retries || []).concat(l.inline_queue || []);
      table(
        "irHistory",
        history,
        [
          "uid",
          "job",
          "status",
          "actor",
          "reason",
          "start_ms",
          "end_ms",
          "sample",
        ],
        l.id,
      );
      $("irInfo").textContent = r
        ? r.job +
          " · " +
          Object.keys(r.samples).length +
          "장 검토 · 미해결 실패 " +
          values(r.samples).filter((x) => x.failed && !x.retry).length +
          "장"
        : "재측정 이력";
    }
    if (r) {
      const available = Object.keys(r.samples).filter(
        (u) => !r.samples[u].retry,
      );
      choices("irUid", [
        ["", "미재측정 전체"],
        ...available.map((u) => [
          u,
          u + (r.samples[u].failed ? " · 실패" : ""),
        ]),
      ]);
      const ready =
        ["READY", "WAIT_RESULT"].includes(l.state) && !l.inline_queue?.length;
      function sendReview(op, args) {
        const evidence = $("irEvidence").value.trim();
        if (!evidence) return problem(Error("검토 근거를 입력하세요."));
        return change(op, l, { ...args, evidence });
      }
      action(
        "irRetry",
        "RETRY_INLINE",
        () =>
          sendReview("RETRY_INLINE", {
            uids: $("irUid").value ? [$("irUid").value] : available,
          }),
        ready && !!available.length,
      );
      action(
        "irAccept",
        "ACCEPT_INLINE",
        () => sendReview("ACCEPT_INLINE", {}),
        ready && !available.some((u) => r.samples[u].failed),
      );
    }
    if (!l) return;
    const washes = (l.rewashes || []).map((w) => ({
      승인: fabStamp(w.ms),
      승인자: w.actor,
      근거: w.evidence,
      이전건조: w.dry,
      잔존하한: w.remaining_nm,
      신규방문: w.jobs,
    }));
    table("washHistory", washes, Object.keys(washes[0] || {}), l.id);
    $("washHistory").hidden = !washes.length;
    if (!l.overdue) return;
    const missing = Object.keys(l.dry).filter(
      (u) =>
        l.reviews?.filter((x) => x.uid === u).at(-1)?.decision !==
        "APPROVAL_REQUIRED",
    );
    $("washRule").textContent =
      "현재 세정 묶음 전체의 두께 검토가 필요합니다. 재세정은 묶음당 1회입니다. " +
      (missing.length
        ? "미검토 또는 하한 미달 · " + missing.join(", ")
        : "검토 완료");
    action(
      "washApprove",
      "APPROVE_REWASH",
      () => {
        const evidence = $("washReason").value.trim();
        if (!evidence) return problem(Error("승인 근거를 입력하세요."));
        return change("APPROVE_REWASH", l, { evidence });
      },
      !missing.length &&
        ["READY", "WAIT_MOVE"].includes(l.state) &&
        l.holds.length === 1,
    );
  }
  return { equipment, lot };
})();
