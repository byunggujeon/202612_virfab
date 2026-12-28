"""Read the published version directly from the delivery archive."""

import csv
import hashlib
import io
import json
import math
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile

ARCHIVE = Path(__file__).resolve().parents[1] / "Virtual_Fab_Spec_v1.0.zip"


def rows(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def check(condition, field):
    if not condition:
        raise ValueError(f"INVALID_MASTER: {field}")


def unique(table, field):
    index = {row[field]: row for row in table}
    check(len(index) == len(table) and "" not in index, field)
    return index


def layout_report(layout):
    def rect(row):
        return tuple(float(row[key + "_um"]) for key in ("xmin", "ymin", "xmax", "ymax"))

    def gap(a, b):
        return math.hypot(max(a[0] - b[2], b[0] - a[2], 0), max(a[1] - b[3], b[1] - a[3], 0))

    def contains(a, b, margin):
        return min(b[0] - a[0], b[1] - a[1], a[2] - b[2], a[3] - b[3]) >= margin

    metal = [r for r in layout if r["layer"].startswith("M1_")]
    contacts = [r for r in layout if r["layer"] == "CONTACT"]
    base = {r["layer"]: rect(r) for r in layout}
    active, poly = base["ACTIVE"], base["POLY"]
    area = math.prod(
        max(0, min(active[i + 2], poly[i + 2]) - max(active[i], poly[i])) for i in (0, 1)
    )
    separation = min(
        gap(rect(a), rect(b)) for a, b in combinations(metal, 2) if a["net"] != b["net"]
    )
    connected = {}
    for net, layer in zip("SDGB", ("ACTIVE", "ACTIVE", "POLY", "BODY")):
        pieces = [r for r in metal if r["net"] == net]
        reached = [rect(r) for r in pieces if r["layer"] == "M1_PAD"]
        for _ in pieces:
            for part in pieces:
                box = rect(part)
                if box not in reached and any(gap(box, prev) == 0 for prev in reached):
                    reached.append(box)
        connected[net] = sum(
            c["net"] == net
            and contains(base[layer], rect(c), 1.5)
            and (net == "G" or gap(poly, rect(c)) >= 2)
            and any(contains(box, rect(c), 2.5) for box in reached)
            for c in contacts
        )
    return {
        "channel_um2": area,
        "contacts": connected,
        "separation_um": separation,
        "short": separation == 0,
        "opens": [n for n, count in connected.items() if not count],
        "spacing_ok": all(gap(rect(a), rect(b)) >= 3 for a, b in combinations(contacts, 2)),
    }


class Master:
    def __init__(self, archive=ARCHIVE):
        with ZipFile(archive) as package:
            manifest = unique(rows(package.read("manifest.csv")), "path")
            files = {
                p: package.read(p) for p in manifest if p.startswith(("master/", "contracts/"))
            }
            digest = hashlib.sha256()
            for path, data in sorted(files.items()):
                check(hashlib.sha256(data).hexdigest() == manifest[path]["sha256"], path)
                digest.update(data)
            self.version = digest.hexdigest()
        self.tables = {Path(p).stem: rows(data) for p, data in files.items() if p.endswith(".csv")}
        self.timing = json.loads(files["master/timing_detail.json"])
        self.validate()
        from .conditions import install

        install(self)
        self.flows = {
            key: [s for s in self.steps if first <= int(s[1:3]) <= last]
            for key, first, last in (
                ("M23", 22, 23),
                ("M20", 20, 23),
                ("M15", 15, 15),
                ("FULL", 1, 23),
            )
        }

    def validate(self):
        tables = self.tables
        for key, size in {
            "modules": 23,
            "visits": 108,
            "equipment": 42,
            "stockers": 6,
            "nodes": 96,
            "layout": 25,
            "recipes": 108,
            "variants": 7,
            "tests": 90,
            "actions": 54,
            "screens": 26,
            "entities": 45,
        }.items():
            check(len(tables[key]) == size, key)
        self.actions = unique(tables["actions"], "command")
        self.tools = unique(tables["equipment"], "id")
        self.recipes = unique(tables["recipes"], "id")
        self.variants = unique([dict(row) for row in tables["variants"]], "id")
        self.steps = unique(tables["visits"], "step")
        self.grid = [(int(d["die_x"]), int(d["die_y"])) for d in tables["die_grid"]]
        valid = {
            (i, j)
            for i in range(-15, 16)
            for j in range(-15, 16)
            if math.hypot(10 * abs(i) + 5, 10 * abs(j) + 5) <= 147
        }
        check(len(self.grid) == 621 and set(self.grid) == valid, "die_grid")
        self.layout = layout_report(tables["layout"])
        check(
            self.layout["contacts"] == {"S": 2, "D": 2, "G": 1, "B": 1}
            and self.layout["spacing_ok"]
            and self.layout["channel_um2"] == 150
            and self.layout["separation_um"] >= 5,
            "layout",
        )
        nodes = unique(tables["nodes"], "node")
        self.coordinates = {k: (float(v["x_m"]), float(v["y_m"])) for k, v in nodes.items()}
        self.links = defaultdict(list)
        self.paths = {}
        for e in tables["edges"]:
            a, b, d, p = e["src"], e["dst"], float(e["distance_m"]), e["policy"]
            check(
                a in nodes
                and b in nodes
                and 0 < d < math.inf
                and p in ("BOTH", "FAB_OUT", "TO_METAL"),
                e,
            )
            self.links[a].append((b, d, p))
            self.links[b].append((a, d, "BOTH" if p == "BOTH" else "EMPTY"))
        seen, todo = set(), [next(iter(nodes))]
        while todo:
            node = todo.pop()
            if node not in seen:
                seen.add(node)
                todo.extend(n for n, _, _ in self.links[node])
        check(seen == nodes.keys(), "network")
        for asset in [*self.tools.values(), *tables["stockers"]]:
            node = nodes[asset["id"]]
            for axis in "xy":
                check(float(node[axis + "_m"]) == float(asset["port_" + axis]), asset)
            check(
                all(
                    int(asset[k]) > 0 for k in ("lp", "units", "slots", "batch_slots") if k in asset
                ),
                asset,
            )
        cells = defaultdict(dict)
        for row in unique(tables["test_resources"], "resource").values():
            cells[row["cell"]][row["kind"]] = row["resource"]
        self.cells = {}
        for cell in cells.values():
            check(
                set(cell) == {"PROBER", "ANALYZER", "CARD"} and cell["PROBER"] in self.tools, cell
            )
            self.cells[cell["PROBER"]] = list(cell.values())
        route = ["INPUT", *self.steps, "END"]
        for i, (name, v) in enumerate(self.steps.items()):
            check(
                int(v["ordinal"]) == i
                and v["predecessor"] == route[i]
                and v["successor"] == route[i + 2]
                and 0 < float(v["cohort_min"]) < math.inf,
                name,
            )
            recipe = self.recipes[v["recipe"]]
            check(
                recipe["step"] == name
                and recipe["group"] == v["group"]
                and recipe["timing"] == v["timing_policy"],
                name,
            )
            for tool in v["choices"].split("|"):
                check(all(self.tools[tool][k] == v[k] for k in ("group", "mode")), name)
                check(v["mode"] != "P" or tool in self.cells, name)
        check(Counter(v["time_source"] for v in self.steps.values())["BUDGET"] == 103, "budget")
        check(
            [(v["module"], v["step"]) for v in self.steps.values() if v["commit"]]
            == [(m["module"], m["end_step"]) for m in tables["modules"]],
            "commit",
        )
        for row in self.variants.values():
            check(
                self.recipes[row["base"]]["step"] == row["step"]
                and row["unit"]
                and row["override"].split("=")[0] in self.recipes[row["base"]]["setting"],
                row,
            )

    def recipe(self, step, changes, settings=None):
        if hasattr(self, "enabled"):
            revision = changes.get(step, self.steps[step]["recipe"])
            record = self.enabled[revision]
            check(record["step_id"] == step, revision)
            return revision, dict(record["effective_parameters"])
        recipe = self.recipes[self.steps[step]["recipe"]]
        params = dict(pair.split("=") for pair in recipe["setting"].split(";") if "=" in pair)
        revision = changes.get(step, recipe["id"])
        if revision != recipe["id"]:
            variant = self.variants[revision]
            check(variant["base"] == recipe["id"], revision)
            key, value = variant["override"].split("=")
            params[key] = value
        if settings and step == "M05.02":
            params.update(
                oxidation_s=str(settings["oxidation_s"]), oxidation_C=str(settings["oxidation_C"])
            )
        return revision, params
