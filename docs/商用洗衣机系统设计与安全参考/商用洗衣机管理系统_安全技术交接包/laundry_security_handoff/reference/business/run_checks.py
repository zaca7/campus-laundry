"""Run local demo checks and save a reproducible evidence summary."""
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import platform
import sqlite3
import unittest

root=Path(__file__).resolve().parent
suite=unittest.defaultTestLoader.discover(str(root),pattern="test_finance_reference.py")
buffer=io.StringIO()
result=unittest.TextTestRunner(stream=buffer,verbosity=2).run(suite)
report={
 "scope":"DEMO local SQLite finance contract reference; not production security validation",
 "executed_at_utc":datetime.now(timezone.utc).isoformat(),
 "python":platform.python_version(),"sqlite":sqlite3.sqlite_version,
 "tests_run":result.testsRun,"failures":len(result.failures),"errors":len(result.errors),
 "skipped":len(result.skipped),"passed":result.wasSuccessful(),
 "external_network_calls":0,"real_customer_or_payment_data":False,
 "production_acceptance_status":"未执行",
 "sha256":{name:hashlib.sha256((root/name).read_bytes()).hexdigest()
  for name in ("finance_reference.py","test_finance_reference.py","README.md")}
}
(root/"test_result.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
(root/"test_output.txt").write_text(buffer.getvalue())
print(json.dumps(report,ensure_ascii=False,indent=2))
raise SystemExit(0 if result.wasSuccessful() else 1)
