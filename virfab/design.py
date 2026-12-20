"""Validate design edits on a private copy of the published equipment and rail graph."""

import math
from decimal import Decimal, InvalidOperation

from .commands import identifier, integer, require
from .conditions import MAX_CONDITIONS
from .planning import validate_route
from .scheduling import HOMES

RAILS = {
    f"{side}{i}": "FE" if side == "N" or i < 4 else "BE" if i < 20 else "TEST"
    for side in "NS"
    for i in range(24)
}
LIMITS = {
    "tox_nm": (80, 84),
    "soak_s": (30, 45),
    "select": ("0.95", 1),
    "condition": ("POR", "LOW"),
    "gas": ("N2", "FGA"),
}


def recipe(m, row):
    require(
        set(row)
        in ({"kind", "id", "template", "unit"}, {"kind", "id", "template", "unit", "value"})
        and identifier(row.get("template"))
        and row["unit"],
        "BAD_UNIT",
    )
    v = m.variants.get(row["template"])
    require(v and v["unit"] == row["unit"], "BAD_UNIT")
    key = row["id"]
    require(key not in m.recipes and key not in m.variants and "@" in key, "INVALID_MASTER")
    param, original = v["override"].split("=")
    value = row.get("value", original)
    require(isinstance(value, str) and 0 < len(value) <= 32, "BAD_VALUE")
    if param not in LIMITS:
        require(value in v["options"], "BAD_VALUE")
    elif v["unit"] == "enum":
        low, high = LIMITS[param]
        require(value in (low, high), "BAD_VALUE")
    else:
        low, high = LIMITS[param]
        try:
            n = Decimal(value)
        except InvalidOperation:
            require(False, "BAD_VALUE")
        require(
            n.is_finite()
            and Decimal(low) <= n <= Decimal(high)
            and (param != "select" or n in (Decimal(low), Decimal(high)))
            and (param != "soak_s" or n == int(n)),
            "BAD_VALUE",
        )
        value = format(n, "f") if param != "soak_s" else str(int(n))
    # A custom revision displaces only an optional suggestion in this private master.
    # Keep the signed archive IDs and user-defined revisions available to existing plans.
    override = f"{param}={value}"
    variants = [x for x in m.variants.values() if x["step"] == v["step"]]
    if len(variants) >= MAX_CONDITIONS:
        optional = [x for x in variants if x.get("suggested")]
        require(optional, "CONDITION_LIMIT")
        replaced = next((x for x in optional if x["override"] == override), optional[-1])
        del m.variants[replaced["id"]]
    m.variants[key] = dict(
        v,
        id=key,
        override=override,
        suggested=False,
        profile=v["profile"] if original == value else key,
    )


def flow(m, row):
    require(
        set(row) - {"visits"} == {"kind", "id", "first", "last"}
        and row["id"] not in m.flows
        and all(identifier(row[k]) and row[k] in m.steps for k in ("first", "last")),
        "INVALID_FLOW",
    )
    steps = [s for s in m.steps if row["first"] <= s <= row["last"]]
    # A dry wafer must reach furnace loading. The fab-out manifest needs its receiving record.
    require(
        steps
        and steps[0] not in ("M20.02", "M21.01", "M22.02", "M23.01")
        and ("M20.01" not in steps or "M21.01" in steps)
        and ("M22.01" not in steps or "M23.01" in steps),
        "INVALID_FLOW",
    )
    visits = row.get("visits", steps)
    validate_route(steps, visits, [])
    m.flows[row["id"]] = list(visits)


def disconnect(m, a, b):
    for source, dest in ((a, b), (b, a)):
        m.links[source] = [edge for edge in m.links[source] if edge[0] != dest]


def connect(m, a, b):
    distance = math.dist(m.coordinates[a], m.coordinates[b])
    for source, dest in ((a, b), (b, a)):
        m.links[source].append((dest, distance, "BOTH"))


def rail(m, row):
    a, b = row["id"], row.get("node")
    require(
        set(row) == {"kind", "id", "node", "enabled"}
        and type(row["enabled"]) is bool
        and a in RAILS
        and identifier(b)
        and b in RAILS
        and RAILS[a] == RAILS[b],
        "INVALID_LINK",
    )
    x, y = m.coordinates[a]
    u, v = m.coordinates[b]
    require((x == u and abs(y - v) == 8) or (y == v and abs(x - u) == 5), "INVALID_LINK")
    require(row["enabled"] != any(t == b for t, _, _ in m.links[a]), "INVALID_LINK")
    (connect if row["enabled"] else disconnect)(m, a, b)


def check_network(m):
    for home in HOMES.values():
        todo, seen = [home], set()
        while todo:
            node = todo.pop()
            if node not in seen:
                seen.add(node)
                todo.extend(n for n, _, p in m.links[node] if p == "BOTH")
        require(
            all(n in seen for n, z in RAILS.items() if z == RAILS[home]), "DISCONNECTED", home=home
        )


def reserved(m):
    return set(m.coordinates) | set(HOMES) | {key for cell in m.cells.values() for key in cell}


def detach(m, key):
    for other, _, _ in list(m.links[key]):
        disconnect(m, key, other)
    del m.links[key], m.coordinates[key]


def remove(m, key):
    detach(m, key)
    m.cells.pop(key, None)
    m.tools.pop(key, None)
    m.timing.pop(key, None)
    m.tables["stockers"] = [v for v in m.tables["stockers"] if v["id"] != key]
    for v in m.steps.values():
        v["choices"] = "|".join(k for k in v["choices"].split("|") if k != key)


def place(m, base, row):
    op, key = row["kind"], row["id"]
    if op == "EMPTY":
        require(set(row) == {"kind", "id"}, "INVALID_MASTER")
        for k in list(m.coordinates):
            if k not in RAILS:
                remove(m, k)
        return
    if op == "LINK":
        rail(m, row)
        return
    station = m.tools.get(key) or next((s for s in m.tables["stockers"] if s["id"] == key), None)
    if op == "REMOVE":
        require(station and set(row) == {"kind", "id"}, "INVALID_MASTER")
        remove(m, key)
        return
    node, y = row.get("node"), row.get("y")
    require(identifier(node) and node in RAILS and integer(y, 1) and y < 52, "INVALID_PORT")
    x, anchor = m.coordinates[node]
    require((y < 22 or 22 < y <= 26) if anchor == 22 else (y > 30 or 26 <= y < 30), "INVALID_PORT")
    common = {"kind", "id", "node", "y"}
    taken = reserved(m)
    if op == "MOVE":
        require(station and set(row) == common, "INVALID_MASTER")
        detach(m, key)
    elif op == "STOCKER":
        require(
            set(row) == common | {"slots"}
            and integer(row["slots"], 1)
            and row["slots"] <= 1000
            and key not in taken,
            "INVALID_MASTER",
        )
        station = {"id": key, "slots": str(row["slots"]), "zone": RAILS[node]}
        m.tables["stockers"].append(station)
    else:
        require(
            op == "TOOL"
            and set(row) == common | {"template", "qualified"}
            and type(row["qualified"]) is bool
            and identifier(row["template"])
            and row["template"] in base.tools
            and key not in taken,
            "INVALID_MASTER",
        )
        template = row["template"]
        station = m.tools[key] = dict(base.tools[template], id=key)
        if template in base.cells:
            resources = (
                base.cells[template] if key == template else [key, key + "-SPA", key + "-CARD"]
            )
            require(
                all(identifier(r) for r in resources) and not taken.intersection(resources),
                "INVALID_MASTER",
            )
            m.cells[key] = list(resources)
        if template in base.timing:
            m.timing[key] = base.timing[template]
        if row["qualified"]:
            for step, v in m.steps.items():
                if template in base.steps[step]["choices"].split("|"):
                    v["choices"] = "|".join(filter(None, (v["choices"], key)))
        else:
            station["exclusion"] = "UNQUALIFIED"
    require(station.get("access", station.get("zone")) == RAILS[node], "ZONE")
    require((x, y) not in m.coordinates.values(), "PORT_CONFLICT")
    station.update(port_x=str(x), port_y=str(y))
    m.coordinates[key] = (x, y)
    connect(m, key, node)
