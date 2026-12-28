import argparse
import csv
import io
import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from virfab import electrical, inline, insights, quality, study
from virfab.commands import Error, identifier, integer, require
from virfab.data import encode
from virfab.store import ROLES, Store, restore

WEB = Path(__file__).parent / "virfab"
logger = logging.getLogger(__name__)


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body, mime="application/json"):
        raw = body if isinstance(body, bytes) else encode(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(raw)

    def request_api(self):
        url = urlsplit(self.path)
        static = {
            "/": ("index.html", "text/html"),
            "/engineer.js": ("engineer.js", "text/javascript"),
            "/improvement.js": ("improvement.js", "text/javascript"),
            "/insights.js": ("insights.js", "text/javascript"),
            "/insights.css": ("insights.css", "text/css"),
            "/realism.js": ("realism.js", "text/javascript"),
            "/realism.css": ("realism.css", "text/css"),
            "/fab.js": ("fab.js", "text/javascript"),
            "/fab.css": ("fab.css", "text/css"),
            "/intake.js": ("intake.js", "text/javascript"),
            "/intake.css": ("intake.css", "text/css"),
            "/inline.js": ("inline.js", "text/javascript"),
            "/inline.css": ("inline.css", "text/css"),
            "/electrical.js": ("electrical.js", "text/javascript"),
            "/electrical.css": ("electrical.css", "text/css"),
            "/dispatch.js": ("dispatch.js", "text/javascript"),
            "/dispatch.css": ("dispatch.css", "text/css"),
            "/tracking.js": ("tracking.js", "text/javascript"),
            "/engineer.css": ("engineer.css", "text/css"),
            "/workspace.js": ("workspace.js", "text/javascript"),
            "/matrix.js": ("matrix.js", "text/javascript"),
            "/workspace.css": ("workspace.css", "text/css"),
            "/experiments.js": ("experiments.js", "text/javascript"),
            "/research.js": ("research.js", "text/javascript"),
            "/monitoring.js": ("monitoring.js", "text/javascript"),
            "/lot_trials.js": ("lot_trials.js", "text/javascript"),
            "/planning.js": ("planning.js", "text/javascript"),
            "/design.js": ("design.js", "text/javascript"),
            "/rms.js": ("rms.js","text/javascript"),
            "/rms.css": ("rms.css","text/css"),
            "/app.js": ("app.js", "text/javascript"),
            "/app.css": ("app.css", "text/css"),
        }
        if url.path in static and self.command == "GET":
            name, mime = static[url.path]
            return self.reply(200, (WEB / name).read_bytes(), mime)
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        require(token, "UNAUTHENTICATED", 401)
        require(url.path.startswith("/api/"), "NOT_FOUND", 404)
        path = [unquote(part) for part in url.path[5:].split("/")]
        store = self.server.store
        query = dict(parse_qsl(url.query))
        if self.command == "GET":
            if len(path) == 3 and path[0] == "runs" and path[2] == "yield-insights.xlsx":
                report = store.query(token, ["runs", path[1], "yield-insights"], query)
                return self.reply(
                    200, study.workbook(insights.sheets(report)),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            if len(path) == 3 and path[0] == "runs" and path[2] == "m23-summary.xlsx":
                wafer_lot = query.pop("wafer_lot", None)
                report = store.query(token, ["runs", path[1], "m23-summary"], query)
                return self.reply(
                    200,
                    electrical.workbook(report, wafer_lot),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            if (
                len(path) == 3
                and path[0] == "runs"
                and path[2] in ("study.xlsx", "study.csv")
            ):
                fmt = path[2].split(".")[1]
                ref = query.pop("ref", None)
                report = store.query(token, ["runs", path[1], "study"], query)
                mime = (
                    "text/csv"
                    if fmt == "csv"
                    else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
                return self.reply(200, study.export(report, ref, fmt), mime)
            if len(path) == 3 and path[-1] == "export.csv":
                query.update(limit=1000)
                require("sample" in query)
                result = store.query(token, ["runs", path[1], "observations"], query)
                require(result["items"], "NOT_FOUND", 404)
                out = io.StringIO()
                writer = csv.DictWriter(
                    out, fieldnames=sorted({k for r in result["items"] for k in r})
                )
                writer.writeheader()
                writer.writerows(result["items"])
                return self.reply(200, out.getvalue().encode("utf-8-sig"), "text/csv")
            return self.reply(200, store.query(token, path, query))
        length = int(self.headers.get("Content-Length", "0"))
        require(
            0 < length <= 1000000 and self.headers.get_content_type() == "application/json",
            "FIELD",
            400,
        )
        cmd = json.loads(self.rfile.read(length))
        require(isinstance(cmd, dict), "FIELD", 400)
        if path == ["recipe-commands"]:
            return self.reply(*store.recipe_command(token, cmd))
        if path == ["recipes", "validate"]:
            return self.reply(200, store.query(token, path, cmd))
        if len(path) == 3 and path[0] == "runs" and path[2] == "notebook":
            return self.reply(200, store.save_note(token, path[1], cmd))
        if (
            len(path) == 3
            and path[0] == "runs"
            and path[2] in ("inline", "inline.xlsx", "inline.csv")
        ):
            if "snapshot" in cmd:
                require(
                    set(cmd) == {"snapshot"}
                    and isinstance(cmd["snapshot"], dict)
                    and set(cmd["snapshot"]) == {"id", "rev"}
                    and identifier(cmd["snapshot"]["id"])
                    and integer(cmd["snapshot"]["rev"], 1),
                    "FIELD",
                )
                report = store.query(token, ["runs", path[1], "analyses"], cmd["snapshot"])
                require(report["metric_rev"] == inline.REV, "VERSION", 409)
            else:
                report = store.query(token, ["runs", path[1], "inline"], cmd)
            if path[2] == "inline":
                return self.reply(200, report)
            fmt = path[2].split(".")[1]
            mime = (
                "text/csv"
                if fmt == "csv"
                else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
            return self.reply(200, inline.export(report, fmt), mime)
        if path in (["compare"], ["compare.xlsx"]):
            report = store.query(token, ["compare"], cmd)
            if path == ["compare.xlsx"]:
                return self.reply(
                    200,
                    study.workbook(quality.sheets(report)),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            return self.reply(200, report)
        if len(path) == 3 and path[0] == "runs":
            if path[2] in ("doe", "yield-plan", "yield-screen"):
                return self.reply(200, store.query(token, path, cmd))
            if path[2] == "yield-experiment.xlsx":
                return self.reply(
                    200, store.query(token, path, cmd),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
        if path == ["history", "delete"]:
            return self.reply(200, store.delete_history(token, cmd))
        if path == ["runs"]:
            return self.reply(*store.command(token, cmd.get("target"), cmd, True))
        require(
            len(path) == 3 and path[0] == "runs" and path[2] in ("commands", "clock"),
            "NOT_FOUND",
            404,
        )
        self.reply(*store.command(token, path[1], cmd))

    def do_GET(self):
        try:
            self.request_api()
        except Error as exc:
            self.reply(exc.status, exc.body)
        except (KeyError, ValueError, TypeError):
            self.reply(400, {"ok": False, "code": "FIELD"})
        except Exception:
            logger.exception("API error")
            self.reply(500, {"ok": False, "code": "SERVICE"})

    do_POST = do_GET


def serve(store, port):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.store = store
    store.restart()

    def worker():
        while True:
            try:
                time.sleep(0.02 if store.tick() else 0.15)
            except Exception:
                logger.exception("Clock transaction rolled back")
                store.restart()

    threading.Thread(target=worker, daemon=True).start()
    print(f"http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="Virtual Fab")
    parser.add_argument("--db", default="virfab.db")
    commands = parser.add_subparsers(dest="op")
    commands.add_parser("serve").add_argument("--port", type=int, default=8011)
    user = commands.add_parser("account")
    user.add_argument("actor")
    user.add_argument("--research-scope")
    user.add_argument("roles", nargs="+", choices=sorted(ROLES))
    commands.add_parser("disable").add_argument("actor")
    commands.add_parser("backup").add_argument("path")
    commands.add_parser("restore").add_argument("path")
    commands.add_parser("check")
    args = parser.parse_args()
    if args.op == "restore":
        return restore(args.path, args.db)
    store = Store(args.db)
    if args.op == "account":
        print(store.account(args.actor, args.roles, args.research_scope))
    elif args.op == "disable":
        store.account(args.actor, [])
    elif args.op == "backup":
        store.backup(args.path)
    elif args.op == "check":
        print(
            store.master.version,
            {key: len(value) for key, value in store.master.tables.items()},
        )
    else:
        serve(store, getattr(args, "port", 8011))


if __name__ == "__main__":
    main()
