"""Run safe, offline reference suites. Execute from any working directory.

Requires the dependencies in requirements.txt; does not install or fetch anything.
No result here authorizes production launch or physical machine operation.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import cryptography
import jsonschema
import importlib.metadata

BASE=Path(__file__).resolve().parent
RUNS=[("CORE","输入 权限与命令准入", "core/run_checks.py", "core/verification_results.json"),
      ("SCHEMA","设备与权益结构契约", "tests/test_bounded_contracts.py", "contracts/validation_report.json"),
      ("DEVICE","设备营业安全门禁", "device/test_deployment_gate.py", "device/verification_results.json"),
      ("FINANCE","资金 权益与审批规则", "business/run_checks.py", "business/test_result.json")]
rows=[]
for sid,name,script,result_file in RUNS:
    proc=subprocess.run([sys.executable,"-B",str(BASE/script)],cwd=BASE,capture_output=True,text=True,timeout=60)
    if proc.returncode:
        print(proc.stdout)
        print(proc.stderr,file=sys.stderr)
        raise SystemExit(f"Reference suite failed: {sid}")
    data=json.loads((BASE/result_file).read_text())
    count=data.get("tests_run",data.get("case_count",data.get("total")))
    failed=data.get("failures",data.get("failed",0))+data.get("errors",0)
    skipped=data.get("skipped",0)
    if type(count) is not int or type(failed) is not int or failed or skipped:
        raise SystemExit(f"Unexpected incomplete result: {sid}")
    rows.append({"id":sid,"name":name,"tests":count,"passed":count,"failed":failed,
                 "skipped":skipped,"status":"本地参考通过","production_status":"未执行",
                 "result_path":result_file,
                 "limitation":"只覆盖交接包参考规则；不验证真实系统、渠道、网络与物理设备"})
summary={"executed_at_utc":datetime.now(timezone.utc).isoformat(),
         "scope":"安全参考与契约验证；非生产安全认证、渗透测试或实机验收",
         "python":platform.python_version(),"cryptography":cryptography.__version__,
         "jsonschema":importlib.metadata.version("jsonschema"),
         "total_tests":sum(x["tests"] for x in rows),"passed":sum(x["passed"] for x in rows),
         "failed":sum(x["failed"] for x in rows),"suites":rows,
         "additional_coverage":"CORE的一个测试包含500个固定种子有效输入；独立审查回归是完整测试子集，不重复相加",
         "production_acceptance_status":"未执行",
         "input_sha256":{str(p.relative_to(BASE)):hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sorted(BASE.rglob("*")) if p.is_file() and p.suffix in (".py", ".json")
                          and not any(x in p.name for x in ("result","report","summary"))}}
(BASE/"verification_summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n")
print(json.dumps({"total_tests":summary["total_tests"],"passed":summary["passed"],"failed":summary["failed"],"suites":rows},ensure_ascii=False,indent=2))
