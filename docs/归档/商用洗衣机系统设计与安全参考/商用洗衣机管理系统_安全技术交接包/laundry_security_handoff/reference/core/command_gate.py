"""Signed command admission only; deliberately contains NO physical execution code.

SQLite demonstrates durable reservation and concurrent replay rejection on one host.
It does not establish power-loss atomicity with a relay, replicated DB durability,
hardware interlock correctness, secure time, production enrollment or key custody.
"""
from dataclasses import dataclass
import hashlib
import sqlite3
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from strict_input import Rejected, bounded_json, exact_fields, identifier, require_integer


DOMAIN = b"LAUNDRY_COMMAND_V1\x00"
FIELDS = frozenset({"version", "tenant_id", "site_id", "device_id", "command_id",
                    "run_id", "authorization_id", "epoch", "sequence", "state_version",
                    "issued_at", "expires_at", "program_id", "action"})


@dataclass(frozen=True)
class VerificationKey:
    public_key: Ed25519PublicKey
    tenant: str
    site: str
    devices: frozenset
    not_before: int
    expires_at: int
    revoked: bool = False

    def __post_init__(self):
        if not isinstance(self.public_key, Ed25519PublicKey) or type(self.revoked) is not bool:
            raise Rejected("KEY_CONFIGURATION_INVALID")
        identifier(self.tenant)
        identifier(self.site)
        if type(self.devices) is not frozenset or not 1 <= len(self.devices) <= 1000:
            raise Rejected("KEY_CONFIGURATION_INVALID")
        for device in self.devices:
            identifier(device)
        require_integer(self.not_before)
        require_integer(self.expires_at)
        if self.not_before >= self.expires_at:
            raise Rejected("KEY_CONFIGURATION_INVALID")


@dataclass(frozen=True)
class Admission:
    new_reservation: bool
    state: str


def verify(raw, kid, signature, keys, now):
    require_integer(now)
    identifier(kid)
    if type(raw) is not bytes or len(raw) > 65536:
        raise Rejected("BODY_TOO_LARGE_OR_TYPE")
    if type(signature) is not bytes or len(signature) != 64:
        raise Rejected("INVALID_SIGNATURE")
    key = keys.get(kid)
    if key is None or key.revoked or not key.not_before <= now < key.expires_at:
        raise Rejected("KEY_NOT_ACTIVE")
    try:
        key.public_key.verify(signature, DOMAIN + raw)
    except InvalidSignature:
        raise Rejected("INVALID_SIGNATURE") from None
    payload = bounded_json(raw)
    exact_fields(payload, FIELDS)
    for name in ("tenant_id", "site_id", "device_id", "command_id", "run_id", "authorization_id", "program_id"):
        identifier(payload[name])
    for name in ("version", "epoch", "sequence", "state_version", "issued_at", "expires_at"):
        require_integer(payload[name])
    if payload["version"] != 1 or payload["action"] != "start":
        raise Rejected("UNSUPPORTED_COMMAND")
    if (payload["tenant_id"] != key.tenant or payload["site_id"] != key.site
            or payload["device_id"] not in key.devices):
        raise Rejected("KEY_SCOPE")
    # 30 s is a conservative demonstration setting, not a vendor compatibility claim.
    if not (payload["issued_at"] <= now < payload["expires_at"]
            and 0 < payload["expires_at"] - payload["issued_at"] <= 30):
        raise Rejected("COMMAND_TIME")
    return payload


class CommandGate:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=2.0, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS device (
          id TEXT PRIMARY KEY, tenant TEXT NOT NULL, site TEXT NOT NULL,
          epoch INTEGER NOT NULL CHECK(epoch >= 0), seq INTEGER NOT NULL,
          version INTEGER NOT NULL, mode TEXT NOT NULL,
          program TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS command (
          device TEXT NOT NULL REFERENCES device(id), id TEXT NOT NULL,
          run TEXT NOT NULL, digest TEXT NOT NULL, state TEXT NOT NULL,
          PRIMARY KEY(device,id), UNIQUE(device,run));
        """)

    def close(self):
        self.db.close()

    def enroll_for_demo(self, device, tenant, site, epoch=7, program="standard"):
        """Test fixture only. Production enrollment needs attestation/physical proof.
        INSERT never replaces an existing device, epoch or dedup history.
        """
        for value in (device, tenant, site, program):
            identifier(value)
        require_integer(epoch)
        self.db.execute("INSERT INTO device VALUES (?,?,?,?,?,?,?,?)",
                        (device, tenant, site, epoch, 0, 1, "idle", program))

    def mark_restart_unknown(self, device):
        """Conservative reboot handling. There is intentionally no unlock/reset helper."""
        identifier(device)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("UPDATE command SET state='execution_unknown' WHERE device=? AND state='reserved_not_executed'", (device,))
            self.db.execute("UPDATE device SET mode='unknown', version=version+1 WHERE id=? AND mode='reserved'", (device,))
            self.db.execute("COMMIT")
        except Exception:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")
            raise

    def admit(self, raw, kid, signature, keys_provider, clock, *, clock_trusted):
        """Providers are trusted live services, never request-body fields.
        Revalidation narrows the admission window; it is not a distributed atomic
        revocation transaction. Production must bind policy/authority version to
        its commit point, and the actuator must check again before any action.
        """
        if clock_trusted is not True:
            raise Rejected("CLOCK_UNTRUSTED")
        payload = verify(raw, kid, signature, keys_provider(), clock())
        digest = hashlib.sha256(raw).hexdigest()
        device = payload["device_id"]
        self.db.execute("BEGIN IMMEDIATE")
        try:
            # Waiting for the lock may have crossed a deadline or revocation.
            verify(raw, kid, signature, keys_provider(), clock())
            row = self.db.execute("SELECT tenant,site,epoch,seq,version,mode,program FROM device WHERE id=?", (device,)).fetchone()
            if row is None:
                raise Rejected("DEVICE_UNKNOWN")
            tenant, site, epoch, seq, version, mode, program = row
            if (tenant, site) != (payload["tenant_id"], payload["site_id"]):
                raise Rejected("DEVICE_SCOPE")
            # Even an old valid signature cannot cross an ownership/control epoch.
            if payload["epoch"] != epoch:
                raise Rejected("EPOCH_MISMATCH")
            prior = self.db.execute("SELECT digest,state FROM command WHERE device=? AND id=?", (device,payload["command_id"])).fetchone()
            if prior:
                if prior[0] != digest:
                    raise Rejected("IDEMPOTENCY_CONFLICT")
                verify(raw, kid, signature, keys_provider(), clock())
                self.db.execute("COMMIT")
                # This response NEVER grants another execution.
                return Admission(False, prior[1])
            if mode != "idle":
                raise Rejected("DEVICE_NOT_IDLE")
            if payload["state_version"] != version:
                raise Rejected("STATE_VERSION_MISMATCH")
            if payload["sequence"] <= seq:
                raise Rejected("SEQUENCE_REPLAY")
            if payload["program_id"] != program:
                raise Rejected("PROGRAM_NOT_APPROVED")
            if self.db.execute("SELECT 1 FROM command WHERE device=? AND run=?", (device,payload["run_id"])).fetchone():
                raise Rejected("RUN_ALREADY_RESERVED")
            self.db.execute("INSERT INTO command VALUES (?,?,?,?,?)",
                            (device,payload["command_id"],payload["run_id"],digest,"reserved_not_executed"))
            self.db.execute("UPDATE device SET seq=?,version=version+1,mode='reserved' WHERE id=?",
                            (payload["sequence"],device))
            verify(raw, kid, signature, keys_provider(), clock())
            self.db.execute("COMMIT")
            return Admission(True, "reserved_not_executed")
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")
            raise
