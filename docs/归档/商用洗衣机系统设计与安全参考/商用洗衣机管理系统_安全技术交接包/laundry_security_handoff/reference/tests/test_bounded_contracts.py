"""Offline schema checks. No network calls and no real equipment/payment actions.

Run with: python test_bounded_contracts.py
Requires jsonschema; the UTC date check is explicitly registered below.
This validates the two reference schemas, not a deployed product.
"""
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import re
from datetime import datetime, timezone
from jsonschema import Draft202012Validator, FormatChecker

BASE = Path(__file__).resolve().parents[1]
CONTRACTS = BASE / "contracts"
FORMATS = FormatChecker()


@FORMATS.checks("date-time")
def utc_datetime(value):
    """Application profile: real UTC dates, seconds, optional 1–6 fractional digits.

jsonschema may omit date-time verification when optional packages are absent.
This explicit check must not silently disappear with dependency changes.
Leap-second timestamps and finer than microsecond precision are rejected by this
reference profile rather than rounded or coerced.
"""
    if not isinstance(value, str):
        return True
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z", value):
        return False
    try:
        datetime.fromisoformat(value[:-1] + "+00:00")
        return True
    except ValueError:
        return False


def changed(base, path, value):
    obj = deepcopy(base)
    cursor = obj
    for key in path[:-1]:
        cursor = cursor[key]
    cursor[path[-1]] = value
    return obj


def main():
    schemas = {}
    examples = {}
    for kind in ("device_capability", "entitlement_lot"):
        schema = json.loads((CONTRACTS / f"{kind}.schema.json").read_text())
        Draft202012Validator.check_schema(schema)
        schemas[kind] = Draft202012Validator(schema, format_checker=FORMATS)
        examples[kind] = json.loads((CONTRACTS / f"{kind}.example.json").read_text())

    cases = []
    def add(cid, kind, valid, path=None, value=None, reason=""):
        obj = examples[kind] if path is None else changed(examples[kind], path, value)
        cases.append((cid, kind, valid, obj, reason))
    d, e = "device_capability", "entitlement_lot"
    add("BC-001", d, True, reason="原演示设备迁移版本后仍可验证，不代表真实设备获准")
    add("BC-002", e, True, reason="原演示权益迁移版本后仍可验证")
    add("BC-003", d, False, ["unexpected"], 1, "拒绝根对象未知字段")
    add("BC-004", d, False, ["identity", "extra"], 1, "拒绝嵌套未知字段")
    add("BC-005", d, True, ["identity", "manufacturer"], "机" * 128, "边界允许 128 个 Unicode 字符")
    add("BC-006", d, False, ["identity", "manufacturer"], "机" * 129, "超长名称拒绝")
    add("BC-007", d, False, ["identity", "manufacturer"], "", "空必要名称拒绝")
    add("BC-008", d, False, ["capability_version"], True, "bool 不等同整数")
    add("BC-009", d, True, ["capability_version"], 2**53 - 1, "安全整数边界可表示；业务版本上限仍另验")
    add("BC-010", d, False, ["capability_version"], 2**53, "超安全整数拒绝")
    add("BC-011", d, False, ["capability_version"], 0, "版本从 1 开始")
    add("BC-012", d, True, ["certification", "evidence_ids"], [f"DEMO-{i}" for i in range(1000)], "证据引用边界允许")
    add("BC-013", d, False, ["certification", "evidence_ids"], [f"DEMO-{i}" for i in range(1001)], "证据引用超过单文档预算拒绝")
    add("BC-014", d, False, ["deployment", "limitations"], [f"限制-{i}" for i in range(101)], "说明数组数量拒绝")
    add("BC-015", d, False, ["command_safety", "physical_effect_note"], "说" * 2001, "说明字段长度拒绝")
    add("BC-016", d, False, ["certification", "reviewed_at"], "2026-02-30T00:00:00Z", "FormatChecker 拒绝不存在日期")
    add("BC-017", d, False, ["certification", "reviewed_at"], "2026-11-30T00:00:00+08:00", "合同要求 UTC Z 表示")
    add("BC-018", d, False, ["command_safety", "remote_interlock_bypass_allowed"], True, "保留禁止绕过联锁")
    add("BC-019", d, False, ["command_safety", "retained_one_shot_start"], True, "保留禁止 retained 启动")
    add("BC-020", d, False, ["deployment", "automatic_cycle_settlement"], True, "未认证演示设备不能自动结算")
    add("BC-021", d, False, ["contract_version"], "draft-1.0", "旧版本不被静默当成新契约")
    add("BC-022", e, False, ["measure", "amount"], True, "货币或次数不可为 bool")
    add("BC-023", e, False, ["measure", "amount"], 1.5, "拒绝小数次数")
    add("BC-024", e, False, ["measure", "amount"], -1, "拒绝负发放量")
    add("BC-025", e, False, ["aggregate_version"], 2**53, "聚合版本整数上界")
    add("BC-026", e, True, ["scope", "site_ids"], [f"DEMO-{i}" for i in range(1000)], "单文档门店范围边界")
    add("BC-027", e, False, ["scope", "site_ids"], [f"DEMO-{i}" for i in range(1001)], "门店范围超预算")
    add("BC-028", e, False, ["scope", "program_ids"], [f"DEMO-{i}" for i in range(257)], "程序列表超预算")
    add("BC-029", e, False, ["scope", "site_ids"], ["DEMO-1", "DEMO-1"], "重复关联拒绝")
    add("BC-030", e, False, ["display_timezone"], "X" * 65, "时区文本长度拒绝")
    add("BC-031", e, False, ["valid_until"], None, "非现金本金无穷到期拒绝")
    add("BC-032", e, False, ["tenant_id"], "租户-1", "标识受固定 ASCII 协议约束")
    add("BC-033", e, False, ["tenant_id"], "DEMO\nforged", "标识换行拒绝")
    add("BC-034", e, False, ["tenant_id"], "ＡDMIN", "全角混淆标识拒绝")
    add("BC-035", e, False, ["scope", "cross_issuer_redemption"], True, "未开放跨发行主体通兑")
    cash = deepcopy(examples[e])
    cash["entitlement_type"] = "cash_principal"
    cash["measure"] = {"kind":"money", "unit":"CNY_fen", "currency":"CNY", "scale":2, "amount":6900}
    cash["source"]["type"] = "paid_topup"
    cash["valid_until"] = None
    cases.append(("BC-036", e, True, cash, "保留现金本金不自动过期语义"))
    projected = deepcopy(examples[e])
    projected["hold_projection"] = [{
        "hold_id":f"DEMO-hold-{i}", "order_id":f"DEMO-order-{i}",
        "fulfillment_id":f"DEMO-fulfillment-{i}", "status":"resolving",
        "amount_in_lot_unit":1, "created_at":"2026-11-30T00:00:00Z",
        "execution_deadline":"2026-11-30T00:00:30Z", "command_id":None,
        "last_event_id":f"DEMO-event-{i}"} for i in range(1001)]
    cases.append(("BC-037", e, False, projected, "冻结投影分页预算"))
    add("BC-038", e, False, ["tenant_id"], "DEMO\n", "拒绝原正则 $ 曾接受的末尾换行")
    add("BC-039", d, False, ["capability_id"], "DEMO\r\n", "拒绝标识 CRLF")
    add("BC-040", e, False, ["owner_id"], "DEMO\u200b", "拒绝标识零宽字符")
    approved = deepcopy(examples[d])
    approved["certification"].update(status="pilot_approved", evidence_ids=["DEMO-evidence"])
    approved["interface"]["vendor_permission"] = "verified"
    approved["interface"]["operations"].update(start="supported", read_run_id="supported")
    approved["run_evidence"].update(native_run_id="supported", command_to_run_correlation="supported",
        actual_vend_source_correlation="supported", boot_id_and_sequence="supported")
    approved["command_safety"].update(deduplication_scope="gateway_persistent",
        deduplication_retention_seconds=7200, sequence_validation="supported",
        highest_control_epoch_survives_reboot="supported", expiry_validation="trusted_utc_with_monotonic_window",
        local_interlocks="vendor_verified")
    approved["deployment"].update(mode="automated_evidence_based", automatic_cycle_settlement=True,
        approved_site_ids=["DEMO-site"])
    cases.append(("BC-041", d, True, approved, "完整的虚构获准结构可通过；不代表实机获得验证"))
    for cid, path, value, reason in [
        ("BC-042", ["command_safety", "deduplication_scope"], "none", "自动营业不能无持久去重"),
        ("BC-043", ["command_safety", "deduplication_retention_seconds"], 0, "自动营业去重保留不能为零"),
        ("BC-044", ["command_safety", "sequence_validation"], "unknown", "自动营业必须校验顺序"),
        ("BC-045", ["run_evidence", "boot_id_and_sequence"], "unknown", "自动营业必须区分重启与顺序"),
        ("BC-046", ["run_evidence", "native_run_id"], "unknown", "获准 L3 不能没有原生运行 ID"),
        ("BC-047", ["interface", "operations", "read_run_id"], "unknown", "获准 L3 必须可读原生运行 ID"),
    ]:
        cases.append((cid, d, False, changed(approved, path, value), reason))
    add("BC-048", d, False, ["deployment", "mode"], "staff_confirmed", "人工确认不豁免营业与物理安全批准")
    manual = deepcopy(approved)
    manual["deployment"].update(mode="staff_confirmed", automatic_cycle_settlement=False)
    manual["certification"]["level"] = "L1_pulse_unconfirmed"
    manual["run_evidence"].update(native_run_id="unknown", start_source="manual_confirmation",
                                  completion_source="manual_confirmation")
    manual["interface"]["operations"]["read_run_id"] = "unknown"
    cases.append(("BC-049", d, True, manual, "虚构已审批人工确认结构；依然不能证明真实物理安全"))
    for cid, path, value, reason in [
        ("BC-050", ["command_safety", "local_interlocks"], "unknown", "人工营业不能使用未知联锁"),
        ("BC-051", ["interface", "vendor_permission"], "pending", "人工营业仍需厂家协议许可"),
        ("BC-052", ["interface", "operations", "start"], "unknown", "人工营业仍需验证启动能力"),
    ]:
        cases.append((cid, d, False, changed(manual, path, value), reason))

    results = []
    for cid, kind, expected, obj, reason in cases:
        errors = list(schemas[kind].iter_errors(obj))
        observed = not errors
        results.append({"id":cid, "schema":kind, "expected_valid":expected,
                        "observed_valid":observed, "passed":observed == expected,
                        "reason":reason, "error_paths":["/".join(map(str,x.path)) for x in errors[:5]]})
    report = {"executed_at":datetime.now(timezone.utc).isoformat(),
        "scope":"两份安全参考 JSON Schema 的结构与格式校验；非生产系统渗透或端到端测试",
        "schema_count":2, "case_count":len(results),
        "passed":sum(x["passed"] for x in results),
        "failed":sum(not x["passed"] for x in results),
        "cases":results,
        "not_validated_by_this_script":[
            "原始请求字节、压缩展开、解析深度、总节点、重复键和无效 Unicode 必须在解析层阻断",
            "JSON Schema 的 readOnly 注解不认证调用者、不授权写入、不核对租户",
            "时区存在性、时间区间顺序、当前有效性和真实业务限额由语义层核验",
            "客户端不能直接写入服务器派生价格、账本、认证或设备能力状态",
            "通过结构验证不证明实际设备安全、资金对账、并发正确性或生产部署已加固"]}
    output = BASE / "contracts" / "validation_report.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({key:report[key] for key in ("schema_count","case_count","passed","failed")}, ensure_ascii=False))
    if report["failed"]:
        for x in results:
            if not x["passed"]:
                print(x)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
