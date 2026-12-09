"""Safe local tests only: synthetic fixtures, no network, no hardware, no secrets."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
from jsonschema import Draft202012Validator
from deployment_gate import evaluate, canonical_digest

HERE=Path(__file__).resolve().parent
policy=json.loads((HERE/'safety_policy.json').read_text())
original_schema=json.loads((HERE/'baseline/device_capability.schema.json').read_text())
original_example=json.loads((HERE/'baseline/device_capability.example.json').read_text())
now=datetime(2026,11,30,12,0,0,tzinfo=timezone.utc)

def fixture():
    c=copy.deepcopy(original_example)
    c['certification'].update(status='pilot_approved',evidence_ids=['DEMO-TEST-EVIDENCE'],reviewer_id='DEMO-TEST-REVIEWER')
    c['interface']['vendor_permission']='verified'
    # A local serial link need not pretend to support TLS. Its authenticated
    # cloud path is a separate security-control evidence record below.
    c['interface']['mutual_authentication']='unsupported'
    c['interface']['operations'].update(start='supported',read_run_id='supported')
    c['run_evidence'].update(native_run_id='supported',command_to_run_correlation='supported',actual_vend_source_correlation='supported',boot_id_and_sequence='supported')
    c['command_safety'].update(deduplication_scope='controller_persistent',deduplication_retention_seconds=604800,highest_control_epoch_survives_reboot='supported',sequence_validation='supported',expiry_validation='trusted_utc_with_monotonic_window',local_interlocks='vendor_verified')
    c['vend_arbitration']['source_binding']='supported'
    c['deployment'].update(mode='automated_evidence_based',automatic_cycle_settlement=True,approved_site_ids=['DEMO-TEST-SITE'])
    record=dict(status='active',tenant_id=c['tenant_id'],capability_digest=canonical_digest(c),policy_version=policy['policy_version'],policy_digest=canonical_digest(policy),reviewer_id=c['certification']['reviewer_id'],approved_site_ids=['DEMO-TEST-SITE'],evidence_ids=['DEMO-TEST-EVIDENCE'],valid_from='2026-11-01T00:00:00Z',valid_until='2026-12-31T00:00:00Z',security_controls={k:'verified' for k in policy['required_network_controls']})
    r={c['capability_id']:record}
    e=dict(tenant_id=c['tenant_id'],site_id='DEMO-TEST-SITE',observed_identity=copy.deepcopy(c['identity']),live_revocation_checked=True,trusted_clock=True,durable_state_healthy=True,quarantined=False)
    return c,r,e

def setpath(value,path,replacement):
    bits=path.split('.')
    for bit in bits[:-1]: value=value[bit]
    value[bits[-1]]=replacement

results=[]
def record_case(name,ok,detail):
    results.append(dict(name=name,status='PASS' if ok else 'FAIL',detail=detail))
    if not ok: raise AssertionError(f'{name}: {detail}')

c,r,e=fixture()
record_case('valid_synthetic_fixture',evaluate(c,r,e,policy,now)==[],evaluate(c,r,e,policy,now))
record_case('local_serial_without_mutual_tls_not_misclassified',c['interface']['mutual_authentication']=='unsupported' and evaluate(c,r,e,policy,now)==[],'Local serial and cloud control authentication are separate.')

legacy_cases=[
 ('command_safety.deduplication_scope','none','PERSISTENT_DEDUP_REQUIRED'),
 ('command_safety.deduplication_retention_seconds',0,'DEDUP_RETENTION_INSUFFICIENT'),
 ('command_safety.sequence_validation','unknown','SEQUENCE_VALIDATION_REQUIRED'),
 ('run_evidence.boot_id_and_sequence','unknown','BOOT_SEQUENCE_REQUIRED'),
 ('run_evidence.native_run_id','unknown','NATIVE_RUN_ID_REQUIRED'),
 ('interface.operations.read_run_id','unsupported','NATIVE_RUN_ID_REQUIRED')
]
legacy=[]
for path,value,code in legacy_cases:
    c,r,e=fixture();setpath(c,path,value)
    # Updating a synthetic trusted approval here isolates semantic safety checks.
    # A real caller cannot self-update its authoritative approval record.
    r[c['capability_id']]['capability_digest']=canonical_digest(c)
    base_accepted=not list(Draft202012Validator(original_schema).iter_errors(c))
    codes=evaluate(c,r,e,policy,now)
    legacy.append(dict(path=path,value=value,baseline_schema_accepts=base_accepted,new_reference_denials=codes))
    record_case('legacy_gap_'+path,base_accepted and code in codes,{'baseline_accepts':base_accepted,'denials':codes})

mutations=[
 ('command_safety.deduplication_retention_seconds',True,'DEDUP_RETENTION_INSUFFICIENT'),
 ('command_safety.deduplication_retention_seconds',604799,'DEDUP_RETENTION_INSUFFICIENT'),
 ('command_safety.highest_control_epoch_survives_reboot','unknown','DURABLE_EPOCH_REQUIRED'),
 ('command_safety.expiry_validation','unknown','EXPIRY_VALIDATION_REQUIRED'),
 ('command_safety.blind_retry_after_unknown',True,'UNSAFE_REPLAY_POLICY'),
 ('command_safety.retained_one_shot_start',True,'UNSAFE_REPLAY_POLICY'),
 ('command_safety.local_interlocks','unknown','LOCAL_SAFETY_UNVERIFIED'),
 ('command_safety.remote_interlock_bypass_allowed',True,'LOCAL_SAFETY_UNVERIFIED'),
 ('run_evidence.start_source','manual_confirmation','NATIVE_EVIDENCE_SOURCE_REQUIRED'),
 ('run_evidence.command_to_run_correlation','unknown','RUN_CORRELATION_REQUIRED'),
 ('run_evidence.vend_credit_is_cycle_start',True,'EVIDENCE_SEMANTICS_INVALID'),
 ('vend_arbitration.source_binding','unknown','VEND_SOURCE_BINDING_REQUIRED'),
 ('vend_arbitration.enabled_entrypoints',['platform_app','coin'],'MULTI_ENTRY_ARBITRATION_REQUIRED'),
 ('offline_policy.new_offline_entitlement_authorization','future_separately_certified_signed_voucher','OFFLINE_AUTHORIZATION_DISABLED'),
 ('offline_policy.maximum_preallocated_uses_per_vend_unit',1,'OFFLINE_BUDGET_MUST_BE_ZERO'),
 ('offline_policy.maximum_signed_voucher_age_seconds',True,'OFFLINE_BUDGET_MUST_BE_ZERO'),
 ('certification.evidence_ids',[],'EVIDENCE_RECORD_MISMATCH'),
 ('certification.valid_until','2026-11-30T12:00:00Z','CAPABILITY_TIME_INVALID'),
 ('certification.valid_until','2027-12-31T00:00:00Z','CAPABILITY_OUTLIVES_APPROVAL'),
 ('certification.reviewed_at','2026-02-31T00:00:00Z','INVALID_GATE_INPUT'),
 ('identity.firmware_version','DEMO-tampered','OBSERVED_IDENTITY_MISMATCH'),
 ('deployment.approved_site_ids',['DEMO-TEST-SITE','DEMO-other-site'],'SITE_SCOPE_EXPANDED')
]
for path,value,code in mutations:
    c,r,e=fixture();setpath(c,path,value);r[c['capability_id']]['capability_digest']=canonical_digest(c)
    codes=evaluate(c,r,e,policy,now)
    record_case('reject_'+path,code in codes,codes)

c,r,e=fixture();c['identity']['model']='DEMO-client-self-approval'
record_case('untrusted_config_cannot_self_approve','CAPABILITY_DIGEST_MISMATCH' in evaluate(c,r,e,policy,now),evaluate(c,r,e,policy,now))
c,r,e=fixture();r={}
record_case('missing_authoritative_approval','APPROVAL_RECORD_MISSING' in evaluate(c,r,e,policy,now),evaluate(c,r,e,policy,now))
c,r,e=fixture();r[c['capability_id']]['status']='revoked'
record_case('revoked_approval','APPROVAL_NOT_ACTIVE' in evaluate(c,r,e,policy,now),evaluate(c,r,e,policy,now))
c,r,e=fixture();r[c['capability_id']]['valid_until']='2026-11-30T12:00:00Z'
record_case('half_open_approval_end','APPROVAL_TIME_INVALID' in evaluate(c,r,e,policy,now),evaluate(c,r,e,policy,now))
for key,val,code in [('tenant_id','DEMO-other-tenant','TENANT_CONTEXT_MISMATCH'),('site_id','DEMO-other-site','SITE_NOT_APPROVED'),('live_revocation_checked',False,'LIVE_REVOCATION_UNCHECKED'),('trusted_clock',False,'TRUSTED_CLOCK_REQUIRED'),('durable_state_healthy',False,'DURABLE_STATE_UNHEALTHY'),('quarantined',True,'DEVICE_QUARANTINED')]:
    c,r,e=fixture();e[key]=val;codes=evaluate(c,r,e,policy,now)
    record_case('environment_'+key,code in codes,codes)
for control in policy['required_network_controls']:
    c,r,e=fixture();r[c['capability_id']]['security_controls'][control]='unknown';codes=evaluate(c,r,e,policy,now)
    record_case('network_control_'+control,'CONTROL_UNVERIFIED:'+control in codes,codes)

for key,value in [('required_network_controls',[]),('automatic_deployment_allowed_status','draft')]:
    c,r,e=fixture();weak_policy=copy.deepcopy(policy);weak_policy[key]=value;codes=evaluate(c,r,e,weak_policy,now)
    record_case('policy_downgrade_'+key,'POLICY_BASELINE_DOWNGRADE' in codes,codes)

for key,value in [('machine_kind','dryer'),('vend_unit_count',2),('vend_unit_count',True)]:
    c,r,e=fixture();e['observed_identity'][key]=value;codes=evaluate(c,r,e,policy,now)
    record_case('observed_identity_'+key+'_'+str(value),bool(set(codes)&{'OBSERVED_IDENTITY_MISMATCH','VEND_UNIT_COUNT_INVALID'}),codes)
c,r,e=fixture();c['identity']['machine_kind']='unknown';e['observed_identity']['machine_kind']='unknown';r[c['capability_id']]['capability_digest']=canonical_digest(c)
codes=evaluate(c,r,e,policy,now)
record_case('unknown_machine_kind','MACHINE_KIND_UNAPPROVED' in codes,codes)

for key,value,expected in [('policy_version','unknown-v999','POLICY_VERSION_UNSUPPORTED'),('required_deduplication_retention_seconds',1,'POLICY_RETENTION_WINDOW_INSUFFICIENT'),('maximum_clock_uncertainty_seconds',True,'POLICY_RISK_WINDOW_INVALID'),('maximum_command_validity_seconds',0,'POLICY_RISK_WINDOW_INVALID')]:
    c,r,e=fixture();changed_policy=copy.deepcopy(policy);changed_policy[key]=value
    # Deliberately update the synthetic approval hash to exercise independent
    # baseline/window checks even if an authorized operator approves bad config.
    r[c['capability_id']]['policy_version']=changed_policy['policy_version'];r[c['capability_id']]['policy_digest']=canonical_digest(changed_policy)
    codes=evaluate(c,r,e,changed_policy,now)
    record_case('policy_integrity_'+key,expected in codes,codes)
c,r,e=fixture();changed_policy=copy.deepcopy(policy);changed_policy['required_deduplication_retention_seconds']+=1
codes=evaluate(c,r,e,changed_policy,now)
record_case('policy_hash_bound_to_approval','POLICY_APPROVAL_MISMATCH' in codes,codes)

report=dict(scope='offline_reference_only_no_network_no_hardware',fixture_status='synthetic_demo_approval_not_real_certification',total=len(results),passed=sum(v['status']=='PASS' for v in results),failed=sum(v['status']=='FAIL' for v in results),tests=results,baseline_contract_gaps=legacy)
(HERE/'verification_results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({k:report[k] for k in ('scope','total','passed','failed')},ensure_ascii=False))
