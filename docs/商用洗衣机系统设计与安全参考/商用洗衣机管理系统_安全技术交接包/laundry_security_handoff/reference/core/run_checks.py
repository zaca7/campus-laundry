from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import platform
import sqlite3
import unittest
import cryptography

root=Path(__file__).resolve().parent
suite=unittest.defaultTestLoader.discover(str(root),pattern="test_guardrails.py")
buffer=io.StringIO()
result=unittest.TextTestRunner(stream=buffer,verbosity=2).run(suite)
report={"scope":"离线安全规则参考；非生产接口或实机验证",
        "executed_at_utc":datetime.now(timezone.utc).isoformat(),
        "python":platform.python_version(),"sqlite":sqlite3.sqlite_version,
        "cryptography":cryptography.__version__,"tests_run":result.testsRun,
        "failures":len(result.failures),"errors":len(result.errors),"skipped":len(result.skipped),
        "passed":result.wasSuccessful(),"production_acceptance_status":"未执行",
        "generated_valid_payloads_within_one_test":500,
        "sha256":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.glob("*.py")}}
(root/"verification_results.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
(root/"test_output.txt").write_text(buffer.getvalue())
print(json.dumps({k:report[k] for k in ("tests_run","failures","errors","skipped","passed")}))
raise SystemExit(0 if result.wasSuccessful() else 1)
