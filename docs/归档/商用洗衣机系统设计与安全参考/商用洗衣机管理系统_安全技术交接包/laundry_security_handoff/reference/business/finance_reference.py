"""DEMO ONLY: local SQLite safety contracts; no payment, device, or network adapter.

All Scope values and provider facts must originate from trusted server-side policy
and verified provider adapters. This module is NOT an authentication layer, a
production ledger, or proof that any external transaction is exactly-once.
"""
from __future__ import annotations
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
import hashlib
import json
import re
import sqlite3
import time
from typing import Callable


class Rejected(ValueError):
    pass


def key(value: str) -> str:
    if type(value) is not str or not re.fullmatch(r"[A-Za-z0-9:_-]{1,120}", value):
        raise Rejected("INVALID_DEMO_IDENTIFIER")
    return value


def integer(value: int, ceiling: int, minimum: int = 1) -> int:
    if type(value) is not int or not minimum <= value <= ceiling:
        raise Rejected("INVALID_INTEGER_OR_LIMIT")
    return value


def digest(value: dict) -> str:
    encoded=json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                       allow_nan=False).encode("ascii")
    if len(encoded)>16_384:
        raise Rejected("REQUEST_TOO_LARGE")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class Scope:
    """Trusted internal context; never build directly from untrusted body fields."""
    tenant: str
    owner: str
    issuer: str
    unit: str

    def __post_init__(self):
        for value in asdict(self).values():
            key(value)


@dataclass(frozen=True)
class Limits:
    # Explicit mandatory policy: deliberately no permissive defaults.
    max_minor: int
    max_quantity: int

    def __post_init__(self):
        integer(self.max_minor, 10**12)
        integer(self.max_quantity, 10**9)


SCHEMA="""
CREATE TABLE IF NOT EXISTS effects (
 tenant TEXT NOT NULL, effect_id TEXT NOT NULL, digest TEXT NOT NULL,
 response TEXT NOT NULL, PRIMARY KEY(tenant,effect_id));
CREATE TABLE IF NOT EXISTS lots (
 tenant TEXT NOT NULL, lot TEXT NOT NULL, owner TEXT NOT NULL, issuer TEXT NOT NULL,
 unit TEXT NOT NULL, granted INTEGER NOT NULL CHECK(granted>0),
 available INTEGER NOT NULL CHECK(available>=0), held INTEGER NOT NULL CHECK(held>=0),
 consumed INTEGER NOT NULL CHECK(consumed>=0),
 PRIMARY KEY(tenant,lot), CHECK(granted=available+held+consumed));
CREATE TABLE IF NOT EXISTS holds (
 tenant TEXT NOT NULL, hold_id TEXT NOT NULL, lot TEXT NOT NULL,
 qty INTEGER NOT NULL CHECK(qty>0),
 state TEXT NOT NULL CHECK(state IN ('held','consumed','released')),
 PRIMARY KEY(tenant,hold_id), FOREIGN KEY(tenant,lot) REFERENCES lots(tenant,lot));
CREATE TABLE IF NOT EXISTS payments (
 tenant TEXT NOT NULL, payment TEXT NOT NULL, owner TEXT NOT NULL, issuer TEXT NOT NULL,
 currency TEXT NOT NULL, captured INTEGER NOT NULL CHECK(captured>0),
 provider_account TEXT NOT NULL,
 refund_reserved INTEGER NOT NULL DEFAULT 0 CHECK(refund_reserved>=0),
 refunded INTEGER NOT NULL DEFAULT 0 CHECK(refunded>=0),
 disputed INTEGER NOT NULL DEFAULT 0 CHECK(disputed>=0),
 PRIMARY KEY(tenant,payment));
CREATE TABLE IF NOT EXISTS refunds (
 tenant TEXT NOT NULL, refund TEXT NOT NULL, payment TEXT NOT NULL,
 amount INTEGER NOT NULL CHECK(amount>0), state TEXT NOT NULL CHECK(state IN ('authorized','completed')),
 provider_ref TEXT, PRIMARY KEY(tenant,refund),
 FOREIGN KEY(tenant,payment) REFERENCES payments(tenant,payment));
CREATE TABLE IF NOT EXISTS provider_refund_bindings (
 provider_account TEXT NOT NULL, provider_ref TEXT NOT NULL,
 tenant TEXT NOT NULL, issuer TEXT NOT NULL, refund TEXT NOT NULL,
 PRIMARY KEY(provider_account,provider_ref),
 FOREIGN KEY(tenant,refund) REFERENCES refunds(tenant,refund));
CREATE TABLE IF NOT EXISTS subscriptions (
 tenant TEXT NOT NULL, subscription TEXT NOT NULL, owner TEXT NOT NULL, issuer TEXT NOT NULL,
 unit TEXT NOT NULL, renew_enabled INTEGER NOT NULL CHECK(renew_enabled IN (0,1)),
 authorization_version INTEGER NOT NULL CHECK(authorization_version>0),
 PRIMARY KEY(tenant,subscription));
CREATE TABLE IF NOT EXISTS cycles (
 tenant TEXT NOT NULL, subscription TEXT NOT NULL, cycle TEXT NOT NULL,
 authorization_version INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN ('prepared','claimed')),
 PRIMARY KEY(tenant,subscription,cycle),
 FOREIGN KEY(tenant,subscription) REFERENCES subscriptions(tenant,subscription));
CREATE TABLE IF NOT EXISTS approvals (
 tenant TEXT NOT NULL, approval TEXT NOT NULL, requester TEXT NOT NULL,
 approver TEXT NOT NULL, action_digest TEXT NOT NULL, expires_at INTEGER NOT NULL,
 consumed INTEGER NOT NULL DEFAULT 0 CHECK(consumed IN (0,1)),
 PRIMARY KEY(tenant,approval), CHECK(requester<>approver));
"""


class FinanceReference:
    def __init__(self, path: str, limits: Limits, *, provider_account: str, clock=None):
        self.path=path
        self.limits=limits
        # Must be a trusted namespace for provider + environment + merchant account.
        self.provider_account=key(provider_account)
        self.clock=clock if clock is not None else lambda:int(time.time())
        if not callable(self.clock): raise Rejected("TRUSTED_CLOCK_REQUIRED")
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    def connect(self):
        db=sqlite3.connect(self.path, timeout=5, isolation_level=None)
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=5000")
        return db

    @contextmanager
    def transaction(self):
        db=self.connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _effect(self, db, scope: Scope, effect: str, body: dict, fn: Callable):
        key(effect)
        fingerprint=digest({"scope":asdict(scope),"body":body})
        prior=db.execute("SELECT digest,response FROM effects WHERE tenant=? AND effect_id=?",
                         (scope.tenant,effect)).fetchone()
        if prior:
            if prior["digest"]!=fingerprint:
                raise Rejected("IDEMPOTENCY_PAYLOAD_MISMATCH")
            return json.loads(prior["response"])
        response=fn()
        db.execute("INSERT INTO effects VALUES(?,?,?,?)",
                   (scope.tenant,effect,fingerprint,json.dumps(response,sort_keys=True)))
        return response

    @staticmethod
    def _scope(row, scope: Scope, unit_field="unit"):
        if (row is None or row["tenant"]!=scope.tenant or row["owner"]!=scope.owner
            or row["issuer"]!=scope.issuer or row[unit_field]!=scope.unit):
            raise Rejected("RESOURCE_NOT_AVAILABLE_IN_SCOPE")
        return row

    def grant(self, scope: Scope, lot: str, quantity: int, stable_grant_key: str):
        key(lot); key(stable_grant_key); integer(quantity,self.limits.max_quantity)
        with self.transaction() as db:
            def apply():
                db.execute("INSERT INTO lots VALUES(?,?,?,?,?,?,?,0,0)",
                           (scope.tenant,lot,scope.owner,scope.issuer,scope.unit,quantity,quantity))
                return {"lot":lot,"granted":quantity}
            return self._effect(db,scope,"grant:"+stable_grant_key,
                                {"op":"grant","lot":lot,"qty":quantity},apply)

    def reserve(self, scope: Scope, lot: str, quantity: int, hold_id: str):
        """Idempotent replay returns the original receipt, not a fresh authorization.

        Callers must re-read current hold/command state before any physical
        execution. A historic 'held' response cannot authorize another run.
        """
        key(lot); key(hold_id); integer(quantity,self.limits.max_quantity)
        with self.transaction() as db:
            def apply():
                row=self._scope(db.execute("SELECT * FROM lots WHERE tenant=? AND lot=?",
                                            (scope.tenant,lot)).fetchone(),scope)
                if row["available"]<quantity:
                    raise Rejected("INSUFFICIENT_QUOTA")
                db.execute("UPDATE lots SET available=available-?,held=held+? WHERE tenant=? AND lot=?",
                           (quantity,quantity,scope.tenant,lot))
                db.execute("INSERT INTO holds VALUES(?,?,?,?, 'held')",
                           (scope.tenant,hold_id,lot,quantity))
                return {"hold":hold_id,"qty":quantity,"state":"held"}
            return self._effect(db,scope,"reserve:"+hold_id,
                                {"op":"reserve","lot":lot,"qty":quantity},apply)

    def finish_hold(self, scope: Scope, hold_id: str, outcome: str):
        """Trusted internal call only. Physical run proof/unknown quarantine is OUTSIDE model.

        'released' must only be called after an independent validated proof that
        releasing cannot authorize a second physical service. This demo never
        automatically releases on a clock timeout.
        """
        key(hold_id)
        if outcome not in ("consumed","released"):
            raise Rejected("INVALID_OUTCOME")
        with self.transaction() as db:
            def apply():
                hold=db.execute("SELECT * FROM holds WHERE tenant=? AND hold_id=?",
                                (scope.tenant,hold_id)).fetchone()
                if hold is None:
                    raise Rejected("HOLD_NOT_FOUND")
                self._scope(db.execute("SELECT * FROM lots WHERE tenant=? AND lot=?",
                                       (scope.tenant,hold["lot"])).fetchone(),scope)
                if hold["state"]!="held":
                    raise Rejected("HOLD_ALREADY_TERMINAL")
                target="consumed" if outcome=="consumed" else "available"
                # target comes from the two literals above, never from input SQL.
                db.execute(f"UPDATE lots SET held=held-?,{target}={target}+? WHERE tenant=? AND lot=?",
                           (hold["qty"],hold["qty"],scope.tenant,hold["lot"]))
                db.execute("UPDATE holds SET state=? WHERE tenant=? AND hold_id=?",
                           (outcome,scope.tenant,hold_id))
                return {"hold":hold_id,"state":outcome}
            return self._effect(db,scope,"finish:"+hold_id,
                                {"op":"finish","outcome":outcome},apply)

    def lot_snapshot(self, scope: Scope, lot: str):
        key(lot)
        with closing(self.connect()) as db:
            return dict(self._scope(db.execute("SELECT * FROM lots WHERE tenant=? AND lot=?",
                                               (scope.tenant,lot)).fetchone(),scope))

    def record_capture(self, scope: Scope, payment: str, amount: int):
        """Called only with verified provider facts. One full capture per payment in this demo."""
        key(payment); integer(amount,self.limits.max_minor)
        if scope.unit not in ("CNY","USD","EUR"):
            raise Rejected("DEMO_CURRENCY_NOT_SUPPORTED")
        with self.transaction() as db:
            def apply():
                db.execute("INSERT INTO payments(tenant,payment,owner,issuer,currency,captured,provider_account) VALUES(?,?,?,?,?,?,?)",
                           (scope.tenant,payment,scope.owner,scope.issuer,scope.unit,amount,self.provider_account))
                return {"payment":payment,"captured":amount}
            return self._effect(db,scope,"capture:"+payment,{"amount":amount,"provider_account":self.provider_account},apply)

    def _payment(self, db, scope, payment):
        row=self._scope(db.execute("SELECT * FROM payments WHERE tenant=? AND payment=?",
                                  (scope.tenant,payment)).fetchone(),scope,"currency")
        if row["provider_account"]!=self.provider_account:
            raise Rejected("PROVIDER_ACCOUNT_MISMATCH")
        return row

    def authorize_refund(self, scope: Scope, payment: str, refund: str, amount: int):
        key(payment); key(refund); integer(amount,self.limits.max_minor)
        with self.transaction() as db:
            def apply():
                p=self._payment(db,scope,payment)
                available=max(0,p["captured"]-p["refunded"]-p["disputed"]-p["refund_reserved"])
                if amount>available:
                    raise Rejected("REFUND_CAPACITY_EXCEEDED")
                db.execute("UPDATE payments SET refund_reserved=refund_reserved+? WHERE tenant=? AND payment=?",
                           (amount,scope.tenant,payment))
                db.execute("INSERT INTO refunds VALUES(?,?,?,?, 'authorized',NULL)",
                           (scope.tenant,refund,payment,amount))
                return {"refund":refund,"authorized":amount}
            return self._effect(db,scope,"refund:"+refund,{"payment":payment,"amount":amount,"provider_account":self.provider_account},apply)

    def record_refund_complete(self, scope: Scope, refund: str, provider_ref: str):
        """Verified completed fact, not refund request response. Never silently discard a late fact."""
        key(refund); key(provider_ref)
        with self.transaction() as db:
            def apply():
                r=db.execute("SELECT * FROM refunds WHERE tenant=? AND refund=?",
                             (scope.tenant,refund)).fetchone()
                if r is None:
                    raise Rejected("UNKNOWN_REFUND_REQUIRES_RECONCILIATION")
                self._payment(db,scope,r["payment"])
                if r["state"]!="authorized":
                    raise Rejected("REFUND_ALREADY_COMPLETED")
                prior=db.execute("SELECT tenant,issuer,refund FROM provider_refund_bindings WHERE provider_account=? AND provider_ref=?",
                                 (self.provider_account,provider_ref)).fetchone()
                if prior is not None:
                    raise Rejected("PROVIDER_REF_ALREADY_BOUND_REQUIRES_RECONCILIATION")
                db.execute("INSERT INTO provider_refund_bindings VALUES(?,?,?,?,?)",
                           (self.provider_account,provider_ref,scope.tenant,scope.issuer,refund))
                db.execute("UPDATE payments SET refund_reserved=refund_reserved-?,refunded=refunded+? WHERE tenant=? AND payment=?",
                           (r["amount"],r["amount"],scope.tenant,r["payment"]))
                db.execute("UPDATE refunds SET state='completed',provider_ref=? WHERE tenant=? AND refund=?",
                           (provider_ref,scope.tenant,refund))
                return {"refund":refund,"state":"completed"}
            return self._effect(db,scope,"complete:"+refund,{"provider_ref":provider_ref,"provider_account":self.provider_account},apply)

    def record_dispute_debit(self, scope: Scope, payment: str, dispute: str, amount: int):
        key(payment); key(dispute); integer(amount,self.limits.max_minor)
        with self.transaction() as db:
            def apply():
                p=self._payment(db,scope,payment)
                if p["disputed"]+amount>p["captured"]:
                    raise Rejected("DISPUTE_PRINCIPAL_REQUIRES_RECONCILIATION")
                db.execute("UPDATE payments SET disputed=disputed+? WHERE tenant=? AND payment=?",
                           (amount,scope.tenant,payment))
                return {"dispute":dispute,"recorded":amount}
            return self._effect(db,scope,"dispute:"+dispute,{"payment":payment,"amount":amount,"provider_account":self.provider_account},apply)

    def payment_snapshot(self, scope: Scope, payment: str):
        key(payment)
        with closing(self.connect()) as db:
            p=dict(self._payment(db,scope,payment))
        p["available_to_refund"]=max(0,p["captured"]-p["refunded"]-p["disputed"]-p["refund_reserved"])
        p["excess_cash_outflow"]=max(0,p["refunded"]+p["disputed"]-p["captured"])
        return p

    def create_subscription(self, scope: Scope, subscription: str):
        key(subscription)
        with self.transaction() as db:
            db.execute("INSERT INTO subscriptions VALUES(?,?,?,?,?,1,1)",
                       (scope.tenant,subscription,scope.owner,scope.issuer,scope.unit))

    def _subscription(self,db,scope,subscription):
        return self._scope(db.execute("SELECT * FROM subscriptions WHERE tenant=? AND subscription=?",
                                     (scope.tenant,subscription)).fetchone(),scope)

    def prepare_cycle(self, scope: Scope, subscription: str, cycle: str):
        key(subscription); key(cycle)
        with self.transaction() as db:
            sub=self._subscription(db,scope,subscription)
            if not sub["renew_enabled"]:
                raise Rejected("RENEWAL_CANCELLED")
            db.execute("INSERT INTO cycles VALUES(?,?,?,?,'prepared') ON CONFLICT DO NOTHING",
                       (scope.tenant,subscription,cycle,sub["authorization_version"]))

    def cancel_renewal(self, scope: Scope, subscription: str):
        key(subscription)
        with self.transaction() as db:
            sub=self._subscription(db,scope,subscription)
            if sub["renew_enabled"]:
                db.execute("UPDATE subscriptions SET renew_enabled=0,authorization_version=authorization_version+1 WHERE tenant=? AND subscription=?",
                           (scope.tenant,subscription))
            claimed=db.execute("SELECT COUNT(*) FROM cycles WHERE tenant=? AND subscription=? AND state='claimed'",
                               (scope.tenant,subscription)).fetchone()[0]
            return {"future_renewal_disabled":True,"claimed_operations_may_settle":claimed}

    def claim_cycle_for_external_send(self, scope: Scope, subscription: str, cycle: str):
        """Last local authorization check, NOT a network payment operation.

        Cancellation after this transaction can race with an in-flight provider
        request. Production must revoke/query provider authorization and reconcile
        late funds; it cannot promise a cross-system atomic cancel.
        """
        key(subscription); key(cycle)
        with self.transaction() as db:
            sub=self._subscription(db,scope,subscription)
            row=db.execute("SELECT * FROM cycles WHERE tenant=? AND subscription=? AND cycle=?",
                           (scope.tenant,subscription,cycle)).fetchone()
            if row is None or row["state"]!="prepared":
                raise Rejected("CYCLE_NOT_CLAIMABLE")
            if not sub["renew_enabled"] or row["authorization_version"]!=sub["authorization_version"]:
                raise Rejected("RENEWAL_AUTHORIZATION_STALE")
            db.execute("UPDATE cycles SET state='claimed' WHERE tenant=? AND subscription=? AND cycle=?",
                       (scope.tenant,subscription,cycle))
            operation_id="lrn_"+digest({"purpose":"laundry-renewal-charge-v1",
              "tenant":scope.tenant,"issuer":scope.issuer,"provider_account":self.provider_account,
              "subscription":subscription,"cycle":cycle})
            return {"operation_id":operation_id,"state":"claimed"}

    def approve_action(self, tenant: str, approval: str, requester: str, approver: str,
                       action: dict, expires_at: int):
        """Caller identities/RBAC must already be verified. IDs represent PEOPLE, not accounts."""
        for v in (tenant,approval,requester,approver): key(v)
        integer(expires_at,2**62)
        if requester==approver: raise Rejected("INVALID_APPROVAL_SEPARATION_OR_EXPIRY")
        self._validate_action(tenant,action)
        fingerprint=digest(action)
        with self.transaction() as db:
            now=integer(self.clock(),2**62,0)
            if not now<expires_at<=now+900:
                raise Rejected("INVALID_APPROVAL_SEPARATION_OR_EXPIRY")
            db.execute("INSERT INTO approvals VALUES(?,?,?,?,?,?,0)",
                       (tenant,approval,requester,approver,fingerprint,expires_at))

    def consume_approval(self, tenant: str, approval: str, action: dict):
        key(tenant);key(approval)
        self._validate_action(tenant,action)
        with self.transaction() as db:
            now=integer(self.clock(),2**62,0)
            row=db.execute("SELECT * FROM approvals WHERE tenant=? AND approval=?",
                           (tenant,approval)).fetchone()
            if row is None or row["consumed"] or now>=row["expires_at"] or digest(action)!=row["action_digest"]:
                raise Rejected("APPROVAL_NOT_VALID")
            db.execute("UPDATE approvals SET consumed=1 WHERE tenant=? AND approval=?",(tenant,approval))
            # The consumption decision must still be valid at its final local
            # check. External execution needs its own live authorization check.
            if integer(self.clock(),2**62,0)>=row["expires_at"]:
                raise Rejected("APPROVAL_EXPIRED_BEFORE_LOCAL_COMMIT")
            return {"approval":approval,"consumed":True}

    def _validate_action(self,tenant,action):
        required={"tenant","issuer","currency","amount_minor","beneficiary","operation","version"}
        if type(action) is not dict or set(action)!=required:
            raise Rejected("APPROVAL_ACTION_FIELDS")
        if action["tenant"]!=tenant: raise Rejected("APPROVAL_TENANT_MISMATCH")
        for name in required-{"amount_minor"}: key(action[name])
        integer(action["amount_minor"],self.limits.max_minor)


def validate_balanced_journal(lines: list[dict], max_minor: int):
    """Check amounts within each tenant/entity/currency; does not post accounting entries."""
    integer(max_minor,10**12)
    if type(lines) is not list or not 2<=len(lines)<=1000:
        raise Rejected("JOURNAL_SIZE")
    totals={}
    for line in lines:
        if type(line) is not dict or set(line)!={"tenant","issuer","currency","account","side","amount"}:
            raise Rejected("JOURNAL_FIELDS")
        for field in ("tenant","issuer","currency","account"): key(line[field])
        if line["side"] not in ("debit","credit"):
            raise Rejected("JOURNAL_SIDE")
        amount=integer(line["amount"],max_minor)
        group=(line["tenant"],line["issuer"],line["currency"])
        totals[group]=totals.get(group,0)+(amount if line["side"]=="debit" else -amount)
    if any(totals.values()): raise Rejected("JOURNAL_UNBALANCED_IN_SCOPE")
    return True
