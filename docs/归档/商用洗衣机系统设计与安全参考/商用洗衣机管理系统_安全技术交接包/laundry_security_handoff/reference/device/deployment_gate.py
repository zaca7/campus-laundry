"""Offline reference for deployment/revalidation decisions; NEVER drives hardware.

The capability object is untrusted configuration. Registry records, environment
identity and policy MUST come from authenticated server-side authorities in a real
implementation. Supplying these objects from an HTTP body would defeat this gate.
This reference does not implement PKI, crypto signature validation, approval
storage, concurrency, storage rollback protection, or hardware verification.
"""
from __future__ import annotations
from datetime import datetime, timezone
import hashlib
import json
import re

REQUIRED_NETWORK_CONTROLS=frozenset({
    'authenticated_network_control_path','per_device_identity',
    'server_identity_validation','broker_or_vendor_scope_isolation',
    'application_command_authorization','active_revocation_enforcement',
    'durable_security_state','validated_local_safety',
})
SUPPORTED_POLICY_VERSION='laundry-device-security-reference-1'

def canonical_digest(value: dict) -> str:
    # Input must first pass strict decoding (no duplicate keys / NaN / infinities).
    # This is a local fixture digest, not an interoperable signing format.
    raw=json.dumps(value,sort_keys=True,separators=(',', ':'),ensure_ascii=False,allow_nan=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def utc(value: str) -> datetime:
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z',value):
        raise ValueError('UTC second timestamp required')
    return datetime.fromisoformat(value[:-1]+'+00:00')


def evaluate(capability: dict, registry: dict, environment: dict, policy: dict, now: datetime) -> list[str]:
    """Returns deterministic denial codes. An empty list means this reference gate
    passes only; every physical execution still needs the independent runtime gate.
    """
    errors=[]
    def require(condition: bool, code: str):
        if not condition and code not in errors:
            errors.append(code)
    try:
        require(now.tzinfo is not None and now.utcoffset().total_seconds()==0,'TIME_CONTEXT_INVALID')
        require(policy.get('policy_version')==SUPPORTED_POLICY_VERSION,'POLICY_VERSION_UNSUPPORTED')
        require(policy.get('automatic_deployment_allowed_status')=='pilot_approved','POLICY_BASELINE_DOWNGRADE')
        require(REQUIRED_NETWORK_CONTROLS.issubset(set(policy.get('required_network_controls',[]))),'POLICY_BASELINE_DOWNGRADE')
        window_names=('maximum_command_validity_seconds','maximum_clock_uncertainty_seconds','maximum_transport_replay_age_seconds','maximum_restore_reconciliation_window_seconds')
        require(all(type(policy.get(k)) is int and 0<=policy[k]<=9007199254740991 for k in window_names),'POLICY_RISK_WINDOW_INVALID')
        require(type(policy.get('required_deduplication_retention_seconds')) is int and 0<policy['required_deduplication_retention_seconds']<=9007199254740991,'POLICY_RISK_WINDOW_INVALID')
        if not errors:
            require(policy['maximum_command_validity_seconds']>0,'POLICY_RISK_WINDOW_INVALID')
            min_window=max(policy['maximum_command_validity_seconds']+2*policy['maximum_clock_uncertainty_seconds'],policy['maximum_transport_replay_age_seconds'],policy['maximum_restore_reconciliation_window_seconds'])
            require(policy['required_deduplication_retention_seconds']>=min_window,'POLICY_RETENTION_WINDOW_INSUFFICIENT')
        if errors:
            return errors
        cid=capability['capability_id']
        record=registry.get(cid)
        require(record is not None,'APPROVAL_RECORD_MISSING')
        if record is None:
            return errors
        require(record.get('status')=='active','APPROVAL_NOT_ACTIVE')
        require(record.get('policy_version')==policy['policy_version'] and record.get('policy_digest')==canonical_digest(policy),'POLICY_APPROVAL_MISMATCH')
        require(record.get('capability_digest')==canonical_digest(capability),'CAPABILITY_DIGEST_MISMATCH')
        require(record.get('tenant_id')==environment['tenant_id']==capability['tenant_id'],'TENANT_CONTEXT_MISMATCH')
        require(environment['site_id'] in record.get('approved_site_ids',[]) and environment['site_id'] in capability['deployment']['approved_site_ids'],'SITE_NOT_APPROVED')
        require(set(capability['deployment']['approved_site_ids']).issubset(set(record.get('approved_site_ids',[]))),'SITE_SCOPE_EXPANDED')
        require(record.get('reviewer_id')==capability['certification']['reviewer_id'],'REVIEWER_RECORD_MISMATCH')
        require(bool(record.get('evidence_ids')) and bool(capability['certification']['evidence_ids']) and set(capability['certification']['evidence_ids']).issubset(set(record['evidence_ids'])),'EVIDENCE_RECORD_MISMATCH')
        require(utc(record['valid_from']) <= now < utc(record['valid_until']),'APPROVAL_TIME_INVALID')
        require(utc(capability['certification']['reviewed_at']) <= now < utc(capability['certification']['valid_until']),'CAPABILITY_TIME_INVALID')
        require(utc(capability['certification']['valid_until'])<=utc(record['valid_until']),'CAPABILITY_OUTLIVES_APPROVAL')
        for key in ('manufacturer','model','machine_kind','control_board_model','control_board_revision','firmware_version','adapter_version','vend_unit_count'):
            require(capability['identity'][key]==environment['observed_identity'].get(key),'OBSERVED_IDENTITY_MISMATCH')
        require(capability['identity']['machine_kind'] in ('washer','dryer','washer_dryer'),'MACHINE_KIND_UNAPPROVED')
        require(type(capability['identity']['vend_unit_count']) is int and type(environment['observed_identity'].get('vend_unit_count')) is int and 1<=capability['identity']['vend_unit_count']<=32,'VEND_UNIT_COUNT_INVALID')
        require(capability['certification']['status']=='pilot_approved','CERTIFICATION_NOT_APPROVED')
        require(capability['deployment']['mode']=='automated_evidence_based' and capability['deployment']['automatic_cycle_settlement'] is True,'AUTOMATIC_MODE_NOT_APPROVED')
        require(capability['certification']['level'] in ('L2_pulse_observed','L3_native_run_correlated'),'EVIDENCE_CLASS_INSUFFICIENT')
        require(capability['interface']['vendor_permission']=='verified','VENDOR_PERMISSION_UNVERIFIED')
        require(capability['interface']['operations']['start']=='supported','START_UNSUPPORTED')
        command=capability['command_safety']
        require(command['deduplication_scope'] in ('gateway_persistent','controller_persistent'),'PERSISTENT_DEDUP_REQUIRED')
        retention=command['deduplication_retention_seconds']
        required_retention=policy['required_deduplication_retention_seconds']
        require(type(retention) is int and type(required_retention) is int and required_retention>0 and retention>=required_retention,'DEDUP_RETENTION_INSUFFICIENT')
        require(command['sequence_validation']=='supported','SEQUENCE_VALIDATION_REQUIRED')
        require(command['highest_control_epoch_survives_reboot']=='supported','DURABLE_EPOCH_REQUIRED')
        require(command['expiry_validation'] in ('trusted_utc_with_monotonic_window','validated_local_window'),'EXPIRY_VALIDATION_REQUIRED')
        require(command['blind_retry_after_unknown'] is False and command['retained_one_shot_start'] is False,'UNSAFE_REPLAY_POLICY')
        require(command['unknown_execution_policy']=='quarantine_reconcile_before_reauthorize','UNKNOWN_EXECUTION_POLICY_INVALID')
        require(command['local_interlocks']=='vendor_verified' and command['remote_interlock_bypass_allowed'] is False,'LOCAL_SAFETY_UNVERIFIED')
        evidence=capability['run_evidence']
        require(evidence['boot_id_and_sequence']=='supported','BOOT_SEQUENCE_REQUIRED')
        require(evidence['command_to_run_correlation']=='supported' and evidence['actual_vend_source_correlation']=='supported','RUN_CORRELATION_REQUIRED')
        require(evidence['vend_credit_is_cycle_start'] is False and evidence['cycle_end_proves_empty_drum'] is False,'EVIDENCE_SEMANTICS_INVALID')
        if capability['certification']['level']=='L3_native_run_correlated':
            require(evidence['native_run_id']=='supported' and capability['interface']['operations']['read_run_id']=='supported','NATIVE_RUN_ID_REQUIRED')
            require(evidence['start_source']=='native_controller' and evidence['completion_source']=='native_controller','NATIVE_EVIDENCE_SOURCE_REQUIRED')
        else:
            require(evidence['start_source'] in ('native_controller','validated_correlated_observation') and evidence['completion_source'] in ('native_controller','validated_correlated_observation'),'VALIDATED_RUN_SOURCE_REQUIRED')
        arbitration=capability['vend_arbitration']
        require(arbitration['source_binding']=='supported','VEND_SOURCE_BINDING_REQUIRED')
        require(bool(arbitration['enabled_entrypoints']) and arbitration['mode']!='unavailable','VEND_ARBITRATION_REQUIRED')
        if len(arbitration['enabled_entrypoints'])>1:
            require(arbitration['mode'] in ('unified_controller','validated_local_arbiter'),'MULTI_ENTRY_ARBITRATION_REQUIRED')
        offline=capability['offline_policy']
        require(policy['new_offline_authorizations_allowed'] is False,'UNSUPPORTED_OFFLINE_POLICY')
        require(offline['new_online_payment_authorization']=='deny_in_initial_release' and offline['new_offline_entitlement_authorization']=='deny','OFFLINE_AUTHORIZATION_DISABLED')
        require(type(offline['maximum_preallocated_uses_per_vend_unit']) is int and offline['maximum_preallocated_uses_per_vend_unit']==0 and type(offline['maximum_signed_voucher_age_seconds']) is int and offline['maximum_signed_voucher_age_seconds']==0,'OFFLINE_BUDGET_MUST_BE_ZERO')
        require(offline['running_cycles_continue_under_local_safety'] is True and offline['reconnect_reconciliation_required'] is True and offline['global_shared_balance_without_preallocation'] is False,'OFFLINE_SAFETY_POLICY_INVALID')
        for control in policy['required_network_controls']:
            require(record.get('security_controls',{}).get(control)=='verified',f'CONTROL_UNVERIFIED:{control}')
        require(environment.get('live_revocation_checked') is True,'LIVE_REVOCATION_UNCHECKED')
        require(environment.get('trusted_clock') is True,'TRUSTED_CLOCK_REQUIRED')
        require(environment.get('durable_state_healthy') is True,'DURABLE_STATE_UNHEALTHY')
        require(environment.get('quarantined') is False,'DEVICE_QUARANTINED')
    except (KeyError,TypeError,ValueError,OverflowError,AttributeError):
        require(False,'INVALID_GATE_INPUT')
    return errors
