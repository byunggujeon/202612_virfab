"""One writer processes a complete timestamp, including derived events."""

from collections import OrderedDict
from heapq import heapify, heappop

from . import batch, data, handoff, p2, pvd, realism, transport
from .maintenance import default_auto_pm
from .physics import DIE_SPEC, MODEL, DomainError
from .scheduling import (
    LIMIT,
    Q_LIMIT,
    duration,
    q_allowed,
    ready_order,
    schedule,
)


def restore_auto_pm(state, master):
    """Migrate only unconfigured thresholds. Never rewrite active service events."""
    due = False
    for key, asset in state["equipment"].items():
        rule = default_auto_pm(master.tools[key]["group"])
        rule.update(asset.get("auto_pm", {}))
        asset["auto_pm"] = rule
        if rule["enabled"] and asset["age"] >= rule["limit_wafers"]:
            due = True
    if state["status"] != "CLOSED" and (
        due or any(lot.get("wait") == "PM_REQUIRED" for lot in state["lots"].values())
    ):
        schedule(state, state["ms"] + 1, 50, "DISPATCH", state["id"])


def initial(master, name, seed):
    assets = {
        name: {
            "id": name,
            "rev": 1,
            "status": "OFFLINE" if tool.get("exclusion") else "IDLE",
            "reason": tool.get("exclusion"),
            "job": None,
            "pm": [],
            "auto_pm": default_auto_pm(tool["group"]),
            "age": 50 if tool["group"] == "MET" else 0,
        }
        for name, tool in master.tools.items()
    }
    state = {
        "id": name,
        "master_rev": master.version,
        "model": MODEL,
        "die_spec": DIE_SPEC,
        "seed": seed,
        "mode": "DYNAMIC",
        "status": "PAUSED",
        "rate": 1,
        "epoch": 0,
        "rev": 1,
        "ms": 0,
        "seq": 0,
        "watermark": 0,
        "until": None,
        "lots": {},
        "equipment": assets,
        "jobs": {},
        "moves": {},
        "experiments": {},
        "holds": {},
        "eps": {},
        "publications": [],
        "queue": [],
        "free": {},
        "stop_reason": "NEW",
    }
    transport.setup(state, master)
    return state


def restore_deadlines(state):
    """Old runs stored actual dry times without scheduling the expiry event."""
    for lot in state["lots"].values():
        if "handoff" in lot or lot["state"] in ("CREATED", "DONE"):
            continue
        lot["handoff"] = "AUTO"
        if "loaded_ms" not in lot:
            for uid, dry in lot["dry"].items():
                schedule(
                    state,
                    max(state["ms"], dry + Q_LIMIT + 1),
                    15,
                    "Q_EXPIRE",
                    lot["id"] + "/M20.01",
                    uid,
                )


def hold(state, lot, code, actor):
    key = "H" + str(len(state["holds"]) + state.get("removed_holds", 0) + 1)
    state["holds"][key] = {
        "id": key,
        "target": lot["id"],
        "code": code,
        "actor": actor,
        "placed_ms": state["ms"],
        "released_ms": None,
        "rev": 1,
    }
    lot["holds"].append(key)
    lot["rev"] += 1
    return key


class Engine:
    def __init__(self, master, model, state, db):
        self.master, self.model, self.s, self.db = master, model, state, db
        self.physical = OrderedDict()

    def dispatch(self):
        s = self.s
        now = s["ms"]
        self.dispatch_remeasure()
        pvd.dispatch(s)
        for lot in list(s["lots"].values()):
            if lot["state"] == "AT_SORTER" and lot.get("auto_split") and not lot.get("sorting"):
                from .sorting import automatic_split

                automatic_split(self, lot)
        # A dispatch pass can only fill ports. Invalidate the affected station on each claim.
        vacancies = {}
        pending = [s["moves"][l["move"]] for l in s["lots"].values() if l["state"] == "WAIT_MOVE"]
        for m in sorted(pending, key=lambda m: (m["requested_ms"], int(m["id"][1:]))):
            lot = s["lots"][m["lot"]]
            if not lot["holds"] and lot["ready_ms"] <= now:
                transport.book(self.master, s, lot, m["dest"], request=m, cache=vacancies)
        lane = any(
            l["dry"] and not l.get("loaded_ms") and not l.get("overdue") for l in s["lots"].values()
        ) or any(
            asset["job"] and s["jobs"][asset["job"]]["step"] == "M20.01"
            for asset in s["equipment"].values()
        )
        # Finish active visits before servicing a tool. A legacy run may already
        # have started a time-critical M20 clean before the new policy took effect.
        for asset in s["equipment"].values():
            if asset["age"] >= asset["auto_pm"]["limit_wafers"]:
                if lane and self.master.tools[asset["id"]]["group"] in ("BIM", "FGA"):
                    continue
                self.auto_pm(asset)
        pressure = False
        for lot in ready_order(self.master, s):
            job = s["jobs"][lot["jobs"][lot["cursor"]]]
            if lot.get("trial_ids"):
                from .lot_trials import pending

                if pending(s, lot, job["step"]):
                    lot["wait"] = "TRIAL_APPROVAL"
                    continue
            if job.get("lock"):
                lot["wait"] = "EPS_REVIEW"
                continue
            if job["state"] == "CANCELLED":
                lot.update(
                    state="PARTIAL_END",
                    lifecycle="PARTIAL_END",
                    wait="EPS_CANCELLED",
                    rev=lot["rev"] + 1,
                )
                continue
            if not transport.claim(s, lot, vacancies):
                lot["wait"] = "SOURCE_PORT"
                continue
            targets = (
                [job["target_uid"]] if job.get("rework") else job.get("batch_uids", lot["uids"])
            )
            step = job["step"]
            visit = self.master.steps[step]
            if (
                step == "M14.01"
                and lot.get("auto_split")
                and s["stations"][lot["location"]]["zone"] == "FE"
            ):
                pressure = pressure or transport.back_pressure(s)
                if pressure:
                    lot["wait"] = "BE_CAPACITY"
                    transport.buffer(self.master, s, lot, vacancies)
                    continue
            if lane and step in ("M19.01", "M21.03"):
                lot["wait"] = "Q_PRIORITY"
                continue
            if step == "M22.01":
                if not handoff.cleared(s, lot):
                    lot["wait"] = "EXIT_BLOCK"
                    continue
                if not lot.get("transfer"):
                    if lot.get("handoff") == "MANUAL":
                        lot["wait"] = "FAB_OUT"
                        continue
                    handoff.approve(s, lot, "SYSTEM", "AUTO")
                    lot["rev"] += 1
                if not handoff.authorized(lot):
                    lot["wait"] = "EXIT_BLOCK"
                    continue
            if step == "M22.02":
                if lot["lifecycle"] != "FAB_OUT":
                    if not handoff.cleared(s, lot) or not handoff.authorized(lot):
                        lot["wait"] = "EXIT_BLOCK"
                        continue
                    self.ship(lot)
                if "transfer" not in lot:
                    self.legacy_transfer(lot)
                if not handoff.authorized(lot):
                    lot["wait"] = "EXIT_BLOCK"
                    continue
            if visit["gate"] == "ACCEPTED" and lot["lifecycle"] != "RECEIVED":
                lot["wait"] = "RECEIPT"
                if lot.get("handoff") == "MANUAL":
                    continue
                self.auto_receive(lot)
                if lot["lifecycle"] != "RECEIVED":
                    continue
            if visit["gate"] == "CHECK_Q":
                if lot["dry"].keys() != set(targets):
                    lot["wait"] = "MISSING_DRY"
                    continue
                if any(not q_allowed(t, now) for t in lot["dry"].values()):
                    self.expire_q(lot)
                    continue
            lot["wait"] = None
            candidates = []
            full = True
            tools = job["tools"]
            # Keep a FOUP already at a working tool on its port while the unit is busy.
            current = lot["location"]
            if current in tools:
                here = s["equipment"][current]
                if here["status"] in ("IDLE", "RUN") and not here.get("unavailable"):
                    tools = [current]
            for tool in tools:
                asset = s["equipment"][tool]
                local = lot["location"] == tool
                if visit["group"] == "BS" and not local:
                    used = transport.occupancy(s, tool)
                    # Keep two child ports free while a pre-approved source is arriving or processing.
                    pending_split = any(
                        (owner := s["lots"].get(slot["lot"]))
                        and owner.get("auto_split")
                        and owner["steps"][owner["cursor"]] in ("M19.02", "M20.01")
                        for slot in used.values()
                    )
                    if pending_split or (
                        step == "M19.02"
                        and lot.get("auto_split")
                        and len(used) > s["stations"][tool]["capacity"] - 3
                    ):
                        continue
                if not local and not transport.vacant(s, tool, vacancies):
                    if not lot["dry"] or lot.get("loaded_ms") or asset["status"] != "IDLE":
                        continue
                    released = transport.yield_port(s, lot, tool)
                    if not released:
                        continue
                    vacancies.pop(tool, None)
                    self.log(50, "YIELD_PORT", released, tool)
                full = False
                busy = asset["status"] == "RUN" or bool(asset["job"])
                if asset["status"] == "PM":
                    lot["wait"] = "PM"
                    continue
                if asset["status"] not in ("IDLE", "RUN") or asset.get("sorting"):
                    continue
                if local and busy:
                    lot["wait"] = "UNIT_BUSY"
                    break
                if asset.get("unavailable"):
                    lot["wait"] = "UNIT_DOWN"
                    continue
                if asset["age"] + len(targets) > asset["auto_pm"]["limit_wafers"] and not (
                    lane and step in ("M20.02", "M21.01")
                ):
                    if asset["auto_pm"]["enabled"]:
                        lot["wait"] = "UNIT_BUSY" if busy else "PM"
                        self.auto_pm(asset)
                        continue
                    if visit["timing_policy"] == "MET" and asset["age"] + len(targets) > 127:
                        lot["wait"] = "PM_REQUIRED"
                        continue
                length, ends, setup = duration(
                    self.master, step, job["params"], tool, asset, len(targets)
                )
                if any(now < b and now + length > a for a, b in asset["pm"]):
                    lot["wait"] = "PM"
                    continue
                if visit["gate"] == "OPEN_Q":
                    if (
                        lot.get("origin_sort")
                        and s["sorts"][lot["origin_sort"]].get("automatic")
                        and (
                            any(
                                not transport.vacant(s, k, vacancies)
                                for k in transport.q_ports(s, lot)
                            )
                        )
                    ):
                        lot["wait"] = "Q_PORT"
                        continue
                    reason = batch.window(self.master, s, lot, tool)
                    if not reason:
                        # Start downstream PM before drying the first wafer.
                        for downstream in transport.q_ports(s, lot):
                            dest = s["equipment"][downstream]
                            if (
                                dest["auto_pm"]["enabled"]
                                and dest["age"] + len(targets) > dest["auto_pm"]["limit_wafers"]
                            ):
                                self.auto_pm(dest)
                                reason = "Q_PM"
                    if reason:
                        lot["wait"] = reason
                        if reason == "Q_TRAFFIC":
                            wake = max(s["free"].values())
                            if lot.get("wake") != wake:
                                schedule(s, wake, 50, "DISPATCH", lot["id"])
                                lot["wake"] = wake
                        continue
                if visit["mode"] == "B" and not batch.layout(
                    self.master, asset, lot, step, targets
                ):
                    lot["wait"] = "DUMMY_REQUIRED"
                    continue
                candidates.append((busy, length, tool, ends, setup))
            if not candidates:
                if full:
                    lot["wait"] = "PORT_FULL"
                    # Keep a free source port for arrivals. While the destination
                    # is running, re-evaluate on the next event before detouring.
                    if (
                        current in self.master.tools
                        and transport.vacant(s, current, vacancies)
                        and any(s["equipment"][t]["status"] == "RUN" for t in tools)
                    ):
                        continue
                    if (not lot["dry"] or lot.get("loaded_ms")) and transport.buffer(
                        self.master, s, lot, vacancies
                    ):
                        continue
                lot["wait"] = lot["wait"] or "RESOURCE"
                if not full and not lane:
                    transport.relieve_blocked(self.master, s, lot, vacancies)
                continue
            choice = (
                candidates[0]
                if len(candidates) == 1
                else min(candidates, key=lambda c: transport.dispatch_cost(self.master, s, lot, c))
            )
            _, length, tool, ends, setup = choice
            asset = s["equipment"][tool]
            lot.update(wait=None)
            if lot["location"] != tool:
                permit = {"M14.01": "TO_METAL", "M22.02": "FAB_OUT"}.get(step)
                if permit == "FAB_OUT" and lot["lifecycle"] != "FAB_OUT":
                    hold(s, lot, "EXIT_BLOCK", "SYSTEM")
                    continue
                transport.book(self.master, s, lot, tool, permit, cache=vacancies)
                continue
            if visit["gate"] == "CHECK_Q":
                lot["loaded_ms"] = now
                job["q_ms"] = {u: now - t for u, t in lot["dry"].items()}
                s["queue"] = [
                    event
                    for event in s["queue"]
                    if not (event[3] == "Q_EXPIRE" and event[4] in lot["jobs"])
                ]
                heapify(s["queue"])
            if visit["gate"] == "OPEN_Q":
                lane = True
            if visit["mode"] == "B":
                batch.load_boat(self.master, asset, lot, job)
            job.update(
                state="RUNNING",
                ready_ms=lot["ready_ms"],
                started_eps=job["eps"],
                tool=tool,
                start_ms=now,
                setup_ms=setup,
                rev=job["rev"] + 1,
                resources=self.master.cells.get(tool, [tool]),
                model=job.get("model", s["model"]),
                attempt=2 if job.get("rework") else 1,
                slot_map=dict(lot["slot_map"]),
                age=asset["age"],
            )
            lot.update(state="RUNNING", rev=lot["rev"] + 1)
            asset.update(job=job["id"], status="RUN", rev=asset["rev"] + 1)
            if "rms" in s:
                from .commands import require
                revision = self.master.enabled[job["recipe"]]
                require(revision["step_id"]==step and job["params"]==revision["effective_parameters"] and tool in revision["supported_tools"],"RECIPE_INCOMPATIBLE")
                job.update(condition_hash=revision["condition_hash"],content_hash=revision["content_hash"],por_recipe_id=revision["por_recipe_id"])
            realism.start(self, asset, job, length)
            if visit["timing_policy"] == "PVD":
                pvd.start(s, job, lot)
                self.log(50, "TRACK_IN", job["id"], None)
                continue
            for i, uid in enumerate(targets):
                if step == "M20.01":
                    schedule(s, now + ends[i] - 15000, 20, "DRY", job["id"], uid)
                schedule(s, now + (ends[i] if ends else length), 20, "WAFER_END", job["id"], uid)
            schedule(s, now + length, 20, "LOT_END", job["id"])
            self.log(50, "TRACK_IN", job["id"], None)

    def auto_pm(self, asset):
        if (
            not asset["auto_pm"]["enabled"]
            or asset["status"] != "IDLE"
            or asset["job"]
            or asset.get("sorting")
            or asset.get("unavailable")
        ):
            return
        now = self.s["ms"]
        end = now + asset["auto_pm"]["duration_min"] * 60000
        if any(now < b and a < end for a, b in asset["pm"]):
            return
        asset["pm"].append([now, end])
        asset.update(status="PM", rev=asset["rev"] + 1)
        asset.setdefault("automatic_services", []).append(
            {
                "start_ms": now,
                "end_ms": end,
                "age": asset["age"],
                "limit_wafers": asset["auto_pm"]["limit_wafers"],
                "actor": asset["auto_pm"]["actor"],
            }
        )
        self.log(50, "AUTO_PM", asset["id"], str(asset["age"]))
        schedule(self.s, end, 5, "AVAILABLE", asset["id"])

    def dispatch_remeasure(self):
        s = self.s
        now = s["ms"]
        for lot in s["lots"].values():
            inline = lot.get("inline_queue")
            request = inline[0] if inline else lot.get("remeasure")
            if not request or request["status"] != "WAITING" or request["ready_ms"] > now:
                continue
            job = s["jobs"][request["job"]]
            asset = s["equipment"][job["tool"]]
            if (
                lot["state"] not in (("READY", "WAIT_RESULT") if inline else ("READY",))
                or lot["location"] != asset["id"]
                or lot["holds"] != [lot["inline_review"]["hold"] if inline else lot["read_hold"]]
                or asset["status"] != "IDLE"
                or (
                    asset["auto_pm"]["enabled"] and asset["age"] >= asset["auto_pm"]["limit_wafers"]
                )
                or any(now < b and now + p2.READ_MS > a for a, b in asset["pm"])
            ):
                continue
            request.update(status="RUNNING", start_ms=now)
            asset.update(status="RUN", job=job["id"], rev=asset["rev"] + 1)
            lot.update(state="RUNNING", rev=lot["rev"] + 1)
            self.log(50, "REMEASURE_START", job["id"], request["id"])
            schedule(s, now + p2.READ_MS, 20, "REMEASURE_END", job["id"], request["uid"])

    def expire_q(self, lot):
        s = self.s
        overdue = lot.setdefault("overdue", {})
        if not overdue:
            if not any(
                s["holds"][key]["code"] == "Q_TIME" and s["holds"][key]["actor"] == "SYSTEM"
                for key in lot["holds"]
            ):
                hold(s, lot, "Q_TIME", "SYSTEM")
            if lot["state"] != "INTERRUPTED":
                lot["wait"] = "Q_REVIEW"
        for uid, t in lot["dry"].items():
            if not q_allowed(t, s["ms"]) and uid not in overdue:
                overdue[uid] = {"expired_ms": t + Q_LIMIT + 1, "decision": "REVIEW"}
                lot["rev"] += 1

    def legacy_transfer(self, lot):
        # Preserve the outgoing slot snapshot on a pre-upgrade transfer in flight.
        saved = lot["manifest"]
        handoff.approve(self.s, lot, "SYSTEM", "LEGACY")
        lot["manifest"] = saved
        lot["transfer"]["manifest"]["slot_map"] = saved
        lot["transfer"]["status"] = "FAB_OUT"

    def ship(self, lot):
        lot.update(lifecycle="FAB_OUT", fab_out_ms=self.s["ms"])
        if "transfer" not in lot:
            self.legacy_transfer(lot)
        transfer = lot["transfer"]
        transfer.update(status="FAB_OUT", rev=transfer["rev"] + 1)

    def auto_receive(self, lot):
        if "transfer" not in lot:
            self.legacy_transfer(lot)
        handoff.receive(self.s, lot, handoff.contents(lot), "SYSTEM", hold)

    def log(self, phase, op, target, detail, seq=None):
        s = self.s
        if seq is None:
            s["seq"] += 1
            seq = s["seq"]
        s["watermark"] += 1
        self.db.execute(
            "INSERT INTO events VALUES(?,?,?,?,?,?,?,?)",
            (s["id"], s["watermark"], s["ms"], phase, seq, op, target, detail),
        )

    def handle(self, phase, seq, op, target, detail):
        s = self.s
        now = s["ms"]
        if op in transport.EVENTS and int(detail or 0) != s["moves"][target]["generation"]:
            self.log(phase, "STALE_MOVE", target, f"{op}@{detail or 0}", seq)
            return
        self.log(phase, op, target, detail, seq)
        if op == "INTAKE":
            s["intake"].pop("wake_ms", None)
            return
        if op == "DISPATCH":
            return
        if op == "EXPIRE":
            exp = s["experiments"][target]
            if exp["status"] == "RESERVED" and exp["expires"] == now:
                from .issuance import unbind

                unbind(s, exp)
                exp.update(status="EXPIRED", rev=exp["rev"] + 1)
            return
        if op in ("PM_START", "AVAILABLE"):
            asset = s["equipment"][target]
            if op == "PM_START":
                asset.update(status="PM")
            else:
                asset.update(
                    status="IDLE" if not asset["job"] else "RESERVED", age=0, condition=None
                )
            asset["rev"] += 1
            return
        if op in transport.EVENTS:
            transport.deliver(s, s["moves"][target], op)
            return
        job = s["jobs"][target]
        lot = s["lots"][job["lot"]]
        asset = s["equipment"][job["tool"]]
        if op in ("RANDOM_FAIL", "AUTO_REPAIR"):
            realism.service(self, op, job, detail)
        elif op == "PVD_END":
            pvd.finish(self, job, detail)
        elif op == "DRY":
            lot["dry"][detail] = now
            schedule(s, now + Q_LIMIT + 1, 15, "Q_EXPIRE", target, detail)
        elif op == "Q_EXPIRE":
            if "loaded_ms" not in lot:
                self.expire_q(lot)
        elif op == "WAFER_END":
            job["completed"][detail] = now
            if "tool_effect" in job:
                job.setdefault("wafer_offsets", {})[detail] = realism.offset(
                    job["tool_effect"], asset["age"]
                )
            try:
                obs = data.finish_wafer(
                    self.db, s, self.model, job, detail, asset["age"], cache=self.physical
                )
                if obs:
                    schedule(s, now, 40, "PUBLISH", target, obs)
            except (DomainError, FloatingPointError):
                hold(s, lot, "MODEL_DOMAIN", "SYSTEM")
                lot["blocked"] = True
            asset["age"] += 1
        elif op == "REMEASURE_END":
            obs = data.finish_wafer(self.db, s, self.model, job, detail, asset["age"], retry=True)
            schedule(s, now, 40, "PUBLISH", target, obs)
            asset.update(status="IDLE", job=None, age=asset["age"] + 1, rev=asset["rev"] + 1)
            lot.update(state="READY", rev=lot["rev"] + 1, ready_ms=now)
            if lot.get("inline_queue"):
                if lot["cursor"] == len(lot["jobs"]):
                    lot["state"] = "WAIT_RESULT"
                request = lot["inline_queue"].pop(0)
                request.update(status="DONE", end_ms=now, sample=obs)
                lot.setdefault("inline_retries", []).append(request)
                lot["inline_review"]["samples"][detail]["retry"] = obs
                return
            lot["remeasure"].update(status="DONE", end_ms=now)
            key = lot.pop("read_hold")
            lot["holds"].remove(key)
            record = s["holds"][key]
            record.update(
                released_ms=now, released_by="SYSTEM", evidence=obs, rev=record["rev"] + 1
            )
        elif op == "PUBLISH":
            review, failed = data.publish(self.db, s, detail)
            if review:
                hold(s, lot, "RESIDUE_REVIEW", "SYSTEM")
            if job["step"] in data.MEASURE and job["model"] != p2.MODEL:
                realism.review_inline(s, lot, job, s["publications"][-1], failed)
            elif failed:
                lot["read_hold"] = hold(s, lot, "REMEASURE_REQUIRED", "SYSTEM")
        elif op == "LOT_END":
            job.update(state="DONE", end_ms=now, rev=job["rev"] + 1)
            asset.update(
                status="IDLE",
                job=None,
                rev=asset["rev"] + 1,
                condition="EXP" if float(job["params"].get("select", 1)) != 1 else "POR",
            )
            lot.update(cursor=lot["cursor"] + 1, ready_ms=now, rev=lot["rev"] + 1, state="READY")
            if job["step"] == "M21.01" and job.get("batch_uids"):
                job["dry_ms"] = dict(lot["dry"])
                if lot["cursor"] < len(lot["steps"]) and lot["steps"][lot["cursor"]] == "M20.01":
                    lot["dry"] = {}
                    lot.pop("loaded_ms", None)
                    lot.pop("forecast", None)
            if job.get("stop_after"):
                key = hold(s, lot, "PLAN_STOP", "SYSTEM")
                s["holds"][key]["after_job"] = job["id"]
                lot["wait"] = "PLAN_STOP"
            if job["step"] in lot.get("sort_stops", []) or (
                job["step"] == "M19.02" and lot.get("auto_split")
            ):
                if job["step"] == "M07.05":
                    lot.update(state="PR_REVIEW", wait="PR_CHECK", checkpoint=job["step"])
                    if job.get("rework"):
                        s["dispositions"][job["rework"]].update(status="REWORKED", end_ms=now)
                else:
                    lot.update(state="AT_SORTER", wait="SORT", checkpoint=job["step"])
            if job["step"] == "M22.01":
                if "transfer" not in lot:
                    self.legacy_transfer(lot)
                if handoff.cleared(s, lot) and handoff.authorized(lot):
                    self.ship(lot)
                else:
                    lot["wait"] = "EXIT_BLOCK"
            if job["step"] == "M22.02":
                if "transfer" not in lot:
                    self.legacy_transfer(lot)
                transfer = lot["transfer"]
                transfer.update(status="AWAIT_SCAN", rev=transfer["rev"] + 1)
                if lot.get("handoff") != "MANUAL":
                    schedule(s, now, 30, "RECEIVE", target)
            if lot["cursor"] == len(lot["jobs"]):
                # PUBLISH follows LOT_END in the same millisecond. Retain the port for review.
                effect = job.get("tool_effect", {})
                if lot["holds"] or effect.get("review") or effect.get("event") == "MEASUREMENT":
                    lot.update(state="WAIT_RESULT")
                else:
                    lot.update(
                        state="DONE",
                        port=None,
                        lifecycle="MODULE_DONE" if lot["steps"][-1] != "M23.01" else "CLOSED",
                    )
        elif op == "RECEIVE" and not lot["holds"]:
            self.auto_receive(lot)

    def step(self):
        s = self.s
        now = s["queue"][0][0]
        s["ms"] = now
        while s["queue"] and s["queue"][0][0] == now:
            _, phase, seq, op, target, detail = heappop(s["queue"])
            self.handle(phase, seq, op, target, detail)
        if "intake" in s:
            from . import intake

            intake.process(self)
        self.dispatch()
        if not s["queue"]:
            flow = transport.congestion(s)
            if flow["status"] == "DEADLOCK":
                detour = transport.relieve(self.master, s, flow["waits"])
                if detour:
                    self.log(50, "RELIEVE_PORT", detour, None)
                else:
                    for row in flow["waits"]:
                        lot = s["lots"][row["lot"]]
                        self.log(50, "DEADLOCK", lot["jobs"][lot["cursor"]], data.encode(row))
        s["rev"] += 1

    def advance(self, until=LIMIT):
        while self.s["queue"] and self.s["queue"][0][0] <= until:
            self.step()
        if until != LIMIT:
            self.s["ms"] = until
