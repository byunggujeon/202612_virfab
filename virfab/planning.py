"""Validate a finite plan against the master process and its inspection windows."""

from collections import Counter

from .commands import integer, require

# Read-only visits within one uninterrupted inspection window share the same material state.
# Keep release inspections, CD checks and all physical transformations mandatory.
OPTIONAL = frozenset(("M03.19", "M05.03", "M06.02", "M11.02", "M12.02", "M14.02", "M16.02"))
INSPECTIONS = OPTIONAL | {
    "M03.06",
    "M03.11",
    "M03.20",
    "M04.03",
    "M05.04",
    "M06.03",
    "M07.04",
    "M07.05",
    "M07.09",
    "M08.05",
    "M09.04",
    "M10.02",
    "M10.03",
    "M12.03",
    "M13.04",
    "M13.07",
    "M15.04",
    "M15.08",
    "M17.04",
    "M17.08",
    "M21.02",
}
# Additional post-strip washes consume time and equipment only in the F08 model.
WASHES = frozenset(("M03.10", "M07.08", "M08.08", "M09.07", "M15.07", "M17.07"))
OPTIONAL_SORTS = frozenset(("M15.09", "M16.03", "M19.02"))
LOCKED = {"M20.01", "M20.02", "M22.01", "M22.02", "M23.01"}


def validate_route(canonical, visits, stops):
    """Retain transformation order, with local exceptions for washes and inspection windows."""
    require(
        isinstance(visits, list)
        and visits
        and len(visits) <= 4 * len(canonical)
        and all(isinstance(k, str) for k in visits),
        "INVALID_FLOW",
        index=0,
    )
    pos = 0

    def check(ok, expected):
        require(
            ok,
            "INVALID_FLOW",
            index=pos,
            expected=expected,
            actual=visits[pos] if pos < len(visits) else None,
        )

    cursor = 0
    while cursor < len(canonical):
        key = canonical[cursor]
        if key in WASHES:
            check(pos < len(visits) and visits[pos] == key, key)
            first = pos
            while pos < len(visits) and visits[pos] == key:
                check(pos - first < 4, "MAX_VISITS")
                pos += 1
            while cursor < len(canonical) and canonical[cursor] == key:
                cursor += 1
            continue
        if key in OPTIONAL_SORTS and (pos >= len(visits) or visits[pos] != key):
            cursor += 1
            continue
        if key not in INSPECTIONS:
            check(pos < len(visits) and visits[pos] == key, key)
            pos += 1
            cursor += 1
            continue
        group = []
        while cursor < len(canonical) and canonical[cursor] in INSPECTIONS:
            group.append(canonical[cursor])
            cursor += 1
        seen = Counter()
        while pos < len(visits) and visits[pos] in group:
            step = visits[pos]
            seen[step] += 1
            check(seen[step] <= 4, "MAX_VISITS")
            pos += 1
        for step in group:
            if step not in OPTIONAL:
                check(step in seen, step)
    check(pos == len(visits), None)
    require(
        isinstance(stops, list)
        and all(integer(n) and n < len(visits) - 1 and visits[n] not in LOCKED for n in stops)
        and len(set(stops)) == len(stops),
        "INVALID_STOP",
    )


def validate_partition(state, rows):
    """Each physical source maps to one complete lot or an exact partition into new FOUPs."""
    sources = {}
    destinations = set(state["lots"])
    carriers = {lot["carrier"] for lot in state["lots"].values()}
    for record in state.get("sorts", {}).values():
        if record["status"] not in ("CANCELLED", "DONE"):
            destinations.update(d["id"] for d in record["destinations"])
            carriers.update(d["carrier"] for d in record["destinations"])
    for row in rows:
        sources.setdefault(row["lot"], []).append(row)
    for name, parts in sources.items():
        lot = state["lots"][name]
        require(any(not row.get("spare") for row in parts), "INVALID_SPLIT")
        if len(parts) == 1:
            require(
                parts[0]["target"] == lot["uids"] and "destination" not in parts[0], "INVALID_SPLIT"
            )
            continue
        require(
            len(parts) <= 3
            and not lot.get("port")
            and all("destination" in part for part in parts),
            "INVALID_SPLIT",
        )
        assigned = set()
        for row in parts:
            dest = row["destination"]
            require(dest["id"] not in destinations and dest["carrier"] not in carriers, "SLOT")
            destinations.add(dest["id"])
            carriers.add(dest["carrier"])
            targets = row["target"]
            require(
                targets == [u for u in lot["uids"] if u in targets]
                and not assigned.intersection(targets),
                "CONSERVATION",
            )
            assigned.update(targets)
        require(assigned == set(lot["uids"]), "CONSERVATION")
    return list(sources)
