#!/usr/bin/env python3
"""使い方: python3 src/run.py [run-generation N | verify | admin-report N | capability]"""
import os
import sys
import json

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from triadlib import cycle, verify, report, capability  # noqa: E402


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "verify"
    if cmd == "run-generation":
        g = int(argv[2])
        r = cycle.run_generation(ROOT, g)
        report.daily(ROOT, g)
        print(json.dumps({"adopted": r["win"], "factor": r["factor"], "value": r["value"], "verdict": r["verdict"]}, ensure_ascii=False))
    elif cmd == "verify":
        res = verify.run(ROOT)
        verify.write_verification(ROOT, res)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 1 if res["violations"] else 0
    elif cmd == "admin-report":
        g = int(argv[2])
        res = verify.run(ROOT)
        print(report.admin(ROOT, g, res, {"problems": os.environ.get("TRIAD_PROBLEMS", ""), "fixes": os.environ.get("TRIAD_FIXES", "")}))
    elif cmd == "capability":
        print(json.dumps(capability.compute(ROOT), ensure_ascii=False))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
