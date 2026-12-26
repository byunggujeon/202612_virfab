"use strict";

const electricalView = (() => {
  let selectedLot = "",
    report = null,
    key = null,
    scope = "",
    ticket = 0;
  const sorts = { lots: [0, 1], wafers: [0, 1] };
  const format = (v) => (v == null ? "—" : v.toLocaleString("ko-KR"));
  function reset() {
    ticket++;
    selectedLot = scope = "";
    key = report = null;
    $("m23Status").textContent = "조회하면 공개된 M23 결과를 표시합니다.";
    $("m23Body").hidden = true;
    for (const id of ["m23Lots", "m23Wafers"]) {
      $(id).replaceChildren();
      $(id).scrollTop = $(id).scrollLeft = 0;
    }
  }
  function choose(lot) {
    selectedLot = lot;
    render();
    $("m23Wafers").scrollTop = 0;
  }
  function draw(kind) {
    const top = kind === "lots";
    const box = $(top ? "m23Lots" : "m23Wafers");
    const rows = report[kind].filter(
      (r) => top || !selectedLot || r.lot === selectedLot,
    );
    if (!top) {
      $("m23Title").textContent =
        (selectedLot || "전체 Lot") + " · Wafer별 요약 " + rows.length + "장";
      $("m23All").disabled = !selectedLot;
    }
    const stat = $("m23Stat").value;
    const columns = [
      { title: top ? "Lot" : "Wafer UID", value: (r) => (top ? r.lot : r.uid) },
      top
        ? {
            title: "공개 / 대상",
            value: (r) => r.published,
            display: (r) => r.published + " / " + r.wafers,
          }
        : { title: "Lot", value: (r) => r.lot },
      {
        title: "수율",
        value: (r) => r.yield_ratio,
        display: (r) =>
          !r.published
            ? "검사 대기"
            : r.yield_ratio == null
              ? "산출 불가"
              : (100 * r.yield_ratio).toFixed(2) +
                "%" +
                (r.published < r.wafers ? " (잠정)" : ""),
      },
      { title: "유효 Die", value: (r) => (r.published ? r.valid : null) },
      ...report.metrics.map((m) => ({
        ...m,
        value: (r) => r.metrics[m.key][stat],
      })),
      ...["PASS", "FAIL", "HOLD"].map((title) => ({
        title,
        value: (r) => (r.published ? r.bins[title] || 0 : null),
      })),
      ...["ioff_pA", "ig_pA"].map((k, i) => ({
        title: (i ? "Ig" : "Ioff") + " 한계 미만",
        value: (r) => (r.published ? r.metrics[k].below_limit : null),
      })),
    ];
    const [index, dir] = sorts[kind];
    const by = columns[index].value;
    rows.sort((a, b) => {
      const x = by(a),
        y = by(b);
      if (x == null || y == null) return Number(x == null) - Number(y == null);
      return dir * (typeof x === "number" ? x - y : x.localeCompare(y));
    });
    const table = node("table", "");
    table.setAttribute("aria-label", top ? "Lot별 요약" : "Wafer별 요약");
    const head = table.createTHead().insertRow(),
      body = table.createTBody();
    columns.forEach((c, i) => {
      const th = node("th", "");
      th.scope = "col";
      const button = node(
        "button",
        c.title + (i === index ? (dir === 1 ? " ↑" : " ↓") : ""),
      );
      if (i === index)
        th.setAttribute("aria-sort", dir === 1 ? "ascending" : "descending");
      button.onclick = () => {
        sorts[kind] = [i, i === index ? -dir : 1];
        draw(kind);
        box.scrollTop = 0;
        box.querySelectorAll("th button")[i].focus({ preventScroll: true });
      };
      th.append(button, node("strong", i === 0 ? "Die Spec" : c.spec || ""));
      head.append(th);
    });
    for (const r of rows) {
      const tr = body.insertRow();
      if (top) {
        tr.classList.toggle("chosen", r.lot === selectedLot);
        tr.onclick = () => choose(r.lot);
      }
      columns.forEach((c, i) => {
        const cell = tr.insertCell(),
          v = c.value(r);
        if (i === 0 && top) {
          const b = node("button", v);
          b.setAttribute("aria-pressed", String(r.lot === selectedLot));
          cell.append(b);
        } else if (c.key) {
          const m = r.metrics[c.key];
          cell.textContent =
            v == null
              ? "—"
              : v.toFixed(
                  c.key === "vth_V" ? 4 : c.key.endsWith("_pA") ? 3 : 2,
                );
          if (r.published) {
            cell.title =
              "수치 " +
              m.n +
              " · 한계 미만 " +
              m.below_limit +
              " · 결측 " +
              m.missing;
            if ($("m23Counts").checked) {
              const amount = node("small", "이탈 " + format(m.out));
              amount.classList.toggle("outside", m.out > 0);
              cell.append(amount);
            }
          }
        } else cell.textContent = c.display ? c.display(r) : format(v);
      });
    }
    box.replaceChildren(table);
  }
  function render() {
    if (!report) return;
    draw("lots");
    draw("wafers");
  }
  $("m23Stat").onchange = $("m23Counts").onchange = render;
  $("m23All").onclick = () => choose("");
  $("find").addEventListener("click", () => {
    key = null;
  });
  for (const id of ["filterLot", "filterUid", "asof", "resultExp"])
    $(id).addEventListener("input", reset);
  function params(filters, ms) {
    const p = new URLSearchParams(filters);
    p.set("as_of", ms);
    return p;
  }
  $("m23Excel").onclick = async () => {
    const active = report;
    if (!active) return;
    const p = params(active.filters, active.as_of_ms);
    if (selectedLot) p.set("wafer_lot", selectedLot);
    const blob = await query("m23-summary.xlsx?" + p);
    if (active.run !== run) return;
    const a = node("a", "");
    a.download = active.run + "-M23-" + active.as_of_ms + ".xlsx";
    a.href = URL.createObjectURL(blob);
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
  async function update(data, filters) {
    const nextScope = JSON.stringify([run, filters]);
    if (scope !== nextScope) {
      reset();
      scope = nextScope;
    }
    // Clock updates with no new M23 shipment or sample must not rebuild the tables.
    const shipped = values(state.lots)
      .filter((l) => l.fab_out_ms <= data.as_of_ms)
      .map((l) => l.id);
    const samples = data.items
      .filter((p) => p.step === "M23.01")
      .map((p) => p.id);
    const next = JSON.stringify([shipped, samples]);
    if (key === next) return;
    key = next;
    const current = ++ticket;
    $("m23Status").textContent = "M23 검사 결과를 집계하고 있습니다.";
    try {
      const result = await query(
        "m23-summary?" + params(filters, data.as_of_ms),
      );
      if (ticket !== current || filters !== filter()) return;
      report = result;
      if (!report.lots.some((l) => l.lot === selectedLot)) selectedLot = "";
      $("m23Body").hidden = !report.lots.length;
      $("m23Status").textContent =
        fabStamp(report.as_of_ms) +
        " 기준 · " +
        (report.lots.length
          ? report.lots.length +
            " Lot · " +
            report.wafers.length +
            "장" +
            (report.filters.experiment
              ? " · 실험에 연결된 공개 결과만 표시"
              : "")
          : "해당 조건의 출고 또는 M23 결과가 없습니다.");
      if (report.lots.length) render();
    } catch (e) {
      if (ticket !== current) return;
      reset();
      $("m23Status").textContent = "M23 요약 조회 실패 · " + e.message;
    }
  }
  return { reset, update };
})();
