"""Local Store throughput probe. Use a fresh Python process per workload."""

import csv
import json
import math
import resource
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from tools.outputs import report_path

from .scenario import Scenario


def p95(samples):
    return round(sorted(samples)[math.ceil(0.95 * len(samples)) - 1] * 1000, 3)


def measure(count):
    a = Scenario(run="R0")
    try:
        store = a.store
        start_bytes = store.path.stat().st_size
        names = [f"R{i}" for i in range(count)]
        ready = Barrier(count)
        for i, name in enumerate(names):
            if i:
                a.run = name
                a.create(101)
            a.lot("Item", 1, "M23")
            a.release("Item")

        def start(name):
            s = store.query(a.token, ["runs", name], {})
            cmd = {
                "id": str(uuid4()),
                "op": "PLAY",
                "target": name,
                "expected_rev": s["rev"],
                "epoch": s["epoch"],
                "reason": "load",
                "args": {"rate": 0},
            }
            ready.wait(timeout=30)
            t = time.perf_counter()
            assert store.command(a.token, name, cmd)[0] == 200
            return time.perf_counter() - t

        with ThreadPoolExecutor(max_workers=count) as pool:
            waits = list(pool.map(start, names))
        started = time.perf_counter()
        queries = []
        steps = 0

        def read(name):
            t = time.perf_counter()
            s = store.query(a.token, ["runs", name, "clock"], {})
            return time.perf_counter() - t, s

        with ThreadPoolExecutor(max_workers=1) as reader:
            while True:
                pending = reader.submit(read, names[steps % count])
                active = store.tick()
                queries.append(pending.result()[0])
                if not active:
                    break
                steps += 1
                time.sleep(0.02)
        duration = time.perf_counter() - started
        states = [read(name)[1] for name in names]
        assert all(
            s["results"]["valid"] == 621 and s["lots"]["Item"]["state"] == "DONE" for s in states
        )
        return {
            "runs": count,
            "commands": count,
            "play_p95_ms": p95(waits),
            "queries": len(queries),
            "query_p95_ms": p95(queries),
            "seconds": round(duration, 3),
            "effective_rate_per_run": round(min(s["ms"] for s in states) / 1000 / duration, 2),
            "db_growth_bytes": store.path.stat().st_size - start_bytes,
            "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        }
    finally:
        a.tmp.cleanup()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        print(json.dumps(measure(int(sys.argv[2]))))
    else:
        rows = [
            json.loads(
                subprocess.check_output(
                    [sys.executable, "-m", "tests.performance", "--worker", str(n)]
                )
            )
            for n in (1, 5, 20)
        ]
        with report_path("performance.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        print(rows)
