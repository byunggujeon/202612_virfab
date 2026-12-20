"""AT-081. Install a source-only copy into an empty directory and use its HTTP API."""

import json
import os
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen
from uuid import uuid4


def installation(check):
    root = Path(__file__).resolve().parents[1]
    with TemporaryDirectory() as temp:
        dest = Path(temp)
        for name in (
            "README.md",
            "pyproject.toml",
            "uv.lock",
            ".python-version",
            "main.py",
            "Virtual_Fab_Spec_v1.0.zip",
        ):
            shutil.copyfile(root / name, dest / name)
        shutil.copytree(
            root / "virfab", dest / "virfab", ignore=shutil.ignore_patterns("__pycache__")
        )
        env = {
            k: v
            for k, v in os.environ.items()
            if k
            not in (
                "PYTHONPATH",
                "VIRTUAL_ENV",
                "UV_PROJECT_ENVIRONMENT",
                "UV_PROJECT",
                "UV_PYTHON",
            )
        }

        def cli(*args):
            return subprocess.check_output(args, cwd=dest, env=env, text=True, timeout=90).strip()

        cli("uv", "sync", "--frozen", "--offline")
        py = str(dest / ".venv/bin/python")
        versions = cli(py, "-c", "import sys,numpy; print(sys.version_info[:2],numpy.__version__)")
        assert versions == "(3, 11) 2.3.5"
        master = cli(py, "main.py", "check").split()[0]
        token = cli(
            py, "main.py", "account", "lab", "ADMIN", "PI", "PNA", "ECO", "OP", "EQ", "QA", "VIEW"
        )

        @contextmanager
        def service(db):
            proc = subprocess.Popen(
                [py, "main.py", "--db", db, "serve", "--port", "0"],
                cwd=dest,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            try:
                base = proc.stdout.readline().strip()
                assert base.startswith("http://127.0.0.1:")

                def api(path, body=None):
                    req = Request(
                        base + "/api/" + path,
                        data=json.dumps(body).encode() if body else None,
                        headers={
                            "Authorization": "Bearer " + token,
                            "Content-Type": "application/json",
                        },
                    )
                    with urlopen(req, timeout=15) as response:
                        return json.load(response)

                with urlopen(base, timeout=10) as home:
                    assert b"Virtual Fab" in home.read()
                yield api
            finally:
                proc.terminate()
                proc.wait(timeout=10)
                proc.stdout.close()

        def command(op, key, rev, args, epoch=None):
            cmd = {
                "id": str(uuid4()),
                "op": op,
                "target": key,
                "expected_rev": rev,
                "args": args,
                "reason": "AT-081",
            }
            if epoch is not None:
                cmd["epoch"] = epoch
            return api("runs" if op == "CREATE_RUN" else "runs/Trial/commands", cmd)

        with service("virfab.db") as api:
            assert api("runs")["items"] == []
            command(
                "CREATE_RUN", "Trial", 0, {"mode": "DYNAMIC", "seed": 101, "master_rev": master}
            )
            command(
                "CREATE_LOT",
                "One",
                0,
                {
                    "product": "NMOS_01",
                    "plan_rev": "M23",
                    "qty": 1,
                    "slot_map": {"W": 1},
                    "carrier": "F",
                },
            )
            command(
                "IMPORT_STATE",
                "One",
                1,
                {
                    "source": "SIM_INPUT",
                    "uid_map": {"W": 1},
                    "model_rev": api("me")["model"],
                    "units": "F08",
                },
            )
            command(
                "CREATE_EXP", "Pilot", 0, {"title": "Test", "objective": "Measure", "scope": "M23"}
            )
            rows = [
                {
                    "lot": "One",
                    "group_id": "REF",
                    "target": ["W"],
                    "step": "M23.01",
                    "tools": ["ETEST-01"],
                }
            ]
            command("EDIT_SPLIT", "Pilot", 1, {"rows": rows, "criteria": "all"})
            command("SUBMIT", "Pilot", 2, {"plan_rev": 1, "split_rev": 1})
            command(
                "RESERVE",
                "Pilot",
                3,
                {
                    "ttl": 1800000,
                    "uids": ["W"],
                    "windows": {"One": [0, 3]},
                    "slot_revs": {"One": 1},
                },
            )
            command("ALLOCATE", "Pilot", 4, {"reservation_rev": 4, "assignments": rows})
            e = api("runs/Trial")["experiments"]["Pilot"]
            command("APPROVE", "Pilot", 5, {"content_hash": e["hash"], "decision": "APPROVE"})
            command(
                "ISSUE", "Pilot", 6, {"approval_ids": [e["hash"]], "expected_revs": e["lot_revs"]}
            )
            command("RELEASE_LOT", "One", 3, {"plan_rev": "M23", "ready_ms": 0})
            s = api("runs/Trial")
            command("STEP", "Trial", s["rev"], {}, s["epoch"])
            saved = api("runs/Trial")
            assert saved["lots"]["One"]["state"] == "RUNNING"
        cli(py, "main.py", "backup", "mid.db")
        cli(py, "main.py", "--db", "copy.db", "restore", "mid.db")
        outcomes = []
        for name in ("virfab.db", "copy.db"):
            with service(name) as api:
                assert api("runs/Trial") == saved
                command("ADVANCE", "Trial", saved["rev"], {"until": 5000000}, saved["epoch"])
                s = api("runs/Trial")
                assert s["lots"]["One"]["state"] == "DONE"
                command("CLOSE", "Trial", s["rev"], {}, s["epoch"])
                outcomes.append(
                    (
                        api("runs/Trial"),
                        api("runs/Trial/events"),
                        api("runs/Trial/observations?experiment=Pilot&limit=1000"),
                    )
                )
        check(
            81,
            (
                versions,
                outcomes[0] == outcomes[1],
                outcomes[1][0]["status"],
                len(outcomes[1][2]["items"]),
            ),
            ("(3, 11) 2.3.5", True, "CLOSED", 621),
        )
