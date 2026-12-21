import json, os, sys, unittest
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
r = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover(here, "test_*.py"))
bad = len(r.failures) + len(r.errors)
json.dump({"passed": r.testsRun - bad, "failed": bad, "total": r.testsRun}, open(os.path.join(here, "last_result.json"), "w"))
sys.exit(1 if bad else 0)
