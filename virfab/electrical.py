"""Lot and wafer summaries over the same published M23 measurements."""

import io
import json
from collections import Counter, defaultdict

from .analysis import die_statistics
from .data import summary
from .physics import DIE_LIMITS, DIE_SPEC

COLUMNS = (
    ("vth_V", "VTH", "Vth (V)"),
    ("ion_uA", "ION", "Ion (µA)"),
    ("ss_mVdec", "SS", "SS (mV/dec)"),
    ("ioff_pA", "IOFF", "Ioff (pA)"),
    ("ig_pA", "IG", "Ig (pA)"),
)


def specification(key, die_spec=DIE_SPEC):
    low, high = DIE_LIMITS[die_spec][key]
    if low is not None and high is not None:
        return f"{low} ~ {high}"
    if key == "ig_pA":
        return f"|Ig| ≤ {high}"
    return f"≥ {low}" if high is None else f"≤ {high}"


def aggregate(lot, uids, samples, values, reasons):
    return {
        "lot": lot,
        "wafers": len(uids),
        "published": len(samples),
        **summary(samples),
        "metrics": {
            key: {**die_statistics(values[key]), "out": reasons[reason]}
            for key, reason, _ in COLUMNS
        },
    }


def report(db, state, pubs, ms, filters):
    # Keep one Lot's raw numeric values for exact percentiles. Each publication
    # contributes once to both levels, even when linked to multiple experiments.
    groups = defaultdict(dict)
    for pub in pubs:
        if pub["step"] == "M23.01":
            groups[pub["lot"]][pub["uid"]] = pub
    # Experiment membership is defined by published observations. For general
    # queries, also show wafers shipped by this instant but still awaiting M23.
    if "experiment" not in filters:
        for lot in state["lots"].values():
            name = lot["id"]
            if lot.get("fab_out_ms", ms + 1) > ms or filters.get("lot", name) != name:
                continue
            if "M23.01" in lot["steps"]:
                for uid in lot["uids"]:
                    if filters.get("uid", uid) == uid:
                        groups[name].setdefault(uid, None)

    lots, wafers = [], []
    for lot, members in sorted(groups.items()):
        totals, causes, samples = defaultdict(list), Counter(), []
        for uid, pub in sorted(members.items()):
            values, reasons = defaultdict(list), Counter()
            if pub:
                raw = db.execute(
                    "SELECT data FROM samples WHERE run=? AND id=? AND published<=?",
                    (state["id"], pub["id"], ms),
                ).fetchone()
                for die in json.loads(raw[0]):
                    reasons.update(die["reasons"])
                    for key, _, _ in COLUMNS:
                        values[key].append(die[key])
                for key, items in values.items():
                    totals[key].extend(items)
                causes.update(reasons)
                samples.append(pub)
            wafer = aggregate(lot, [uid], [pub] if pub else [], values, reasons)
            wafers.append(dict(wafer, uid=uid))
        lots.append(aggregate(lot, members, samples, totals, causes))
    return {
        "run": state["id"],
        "as_of_ms": ms,
        "filters": filters,
        "metrics": [
            {"key": key, "title": title, "spec": specification(key, state.get("die_spec", 1))}
            for key, _, title in COLUMNS
        ],
        "lots": lots,
        "wafers": wafers,
    }


def workbook(report, wafer_lot=None):
    import xlsxwriter

    buf = io.BytesIO()
    metrics = report["metrics"]
    stats = [
        ("mean", "평균"),
        ("out", "이탈 수"),
        ("median", "중앙값"),
        ("p05", "P05"),
        ("p95", "P95"),
        ("sd", "표준편차"),
        ("n", "유효 수치"),
        ("below_limit", "한계 미만"),
        ("missing", "결측"),
    ]
    options = {
        "in_memory": True,
        "strings_to_formulas": False,
        "strings_to_urls": False,
    }
    with xlsxwriter.Workbook(buf, options) as book:
        heading = book.add_format(
            {"bold": True, "bg_color": "#144E59", "font_color": "white"}
        )
        spec = book.add_format(
            {"bold": True, "bg_color": "#DCF1EB", "font_color": "#065D54"}
        )
        decimal = book.add_format({"num_format": "0.0000"})
        percent = book.add_format({"num_format": "0.00%"})
        for name, key in (("Lot", "lots"), ("Wafer", "wafers")):
            sheet = book.add_worksheet(name)
            scope = dict(report["filters"])
            if key == "wafers" and wafer_lot:
                scope["lot"] = wafer_lot
            label = " · ".join(f"{k}={v}" for k, v in scope.items()) or "전체"
            sheet.merge_range(
                0,
                0,
                0,
                10,
                f"{report['run']}   /   기준 {report['as_of_ms']} ms   /   {label}",
                heading,
            )
            columns = [
                "Lot",
                "Wafer UID" if key == "wafers" else "대상 장수",
                "공개 장수",
                "수율",
                "유효 Die",
                "PASS",
                "FAIL",
                "HOLD",
            ]
            sheet.merge_range(
                1, 0, 1, len(columns) - 1, "개별 Die Spec · 이탈 수는 중복 가능", spec
            )
            for stat, title in stats:
                if stat in ("mean", "median", "p05", "p95", "out"):
                    sheet.write_row(1, len(columns), [m["spec"] for m in metrics], spec)
                for metric in metrics:
                    label = metric["title"]
                    if stat in ("out", "n", "below_limit", "missing"):
                        label = label.split()[0]
                    columns.append(f"{title} {label}")
            sheet.write_row(2, 0, columns, heading)
            sheet.freeze_panes(3, 2)
            sheet.set_column(0, len(columns) - 1, 23)
            sheet.set_column(2, 7, 13)
            sheet.set_column(0, 1, 28)
            row = 2
            for entry in report[key]:
                if key == "wafers" and wafer_lot and entry["lot"] != wafer_lot:
                    continue
                row += 1
                sheet.write_row(
                    row,
                    0,
                    [
                        entry["lot"],
                        entry.get("uid", entry["wafers"]),
                        entry["published"],
                    ],
                )
                if entry["yield_ratio"] is not None:
                    sheet.write(row, 3, entry["yield_ratio"], percent)
                else:
                    sheet.write(
                        row, 3, "산출 불가" if entry["published"] else "검사 대기"
                    )
                if not entry["published"]:
                    continue
                sheet.write_row(
                    row,
                    4,
                    [
                        entry["valid"],
                        *(entry["bins"].get(k, 0) for k in ("PASS", "FAIL", "HOLD")),
                    ],
                )
                col = 8
                for stat, _ in stats:
                    for m in metrics:
                        value = entry["metrics"][m["key"]][stat]
                        sheet.write(
                            row,
                            col,
                            value,
                            decimal if isinstance(value, float) else None,
                        )
                        col += 1
            if row > 2:
                sheet.autofilter(2, 0, row, len(columns) - 1)
    return buf.getvalue()
