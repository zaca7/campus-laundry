"""Safe offline tests. No network, live payment, physical device or production data."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import random
import tempfile
import threading
import unittest
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from strict_input import Rejected, bounded_json, require_integer, identifier, exact_fields, Limits
from authorization import Context, Resource, authorize
from command_gate import CommandGate, VerificationKey, DOMAIN

NOW = 1800000000


class InputTests(unittest.TestCase):
    def test_valid_chinese_and_quoted_braces(self):
        raw = json.dumps({"text": '洗衣 [ { " } ]', "amount": 100}, ensure_ascii=False).encode()
        self.assertEqual(bounded_json(raw)["amount"], 100)

    def test_integer_upper_boundary(self):
        self.assertEqual(bounded_json(b"9007199254740991"), 9007199254740991)

    def test_human_text_preserved(self):
        self.assertEqual(bounded_json('"e\u0301"'.encode()), 'e\u0301')

    def test_bools_are_not_money(self):
        with self.assertRaises(Rejected):
            require_integer(True)

    def test_negative_money_denied(self):
        with self.assertRaises(Rejected):
            require_integer(-1)

    def test_identifier_newline(self):
        with self.assertRaises(Rejected):
            identifier("DEMO\n")

    def test_identifier_bidi(self):
        with self.assertRaises(Rejected):
            identifier("DEMO\u202eROOT")

    def test_unknown_field(self):
        with self.assertRaises(Rejected):
            exact_fields({"amount":1,"is_admin":True},{"amount"})

    def test_missing_field(self):
        with self.assertRaises(Rejected):
            exact_fields({}, {"amount"})

    def test_bad_limit_type(self):
        with self.assertRaises(Rejected): Limits(depth=True)

    def test_bad_limit_zero(self):
        with self.assertRaises(Rejected): Limits(nodes=0)

    def test_bad_limit_unbounded(self):
        with self.assertRaises(Rejected): Limits(body_bytes=10**12)

    def test_bad_limit_negative(self):
        with self.assertRaises(Rejected): Limits(array_items=-1)

    def test_nodes_budget(self):
        with self.assertRaisesRegex(Rejected,"NODE_LIMIT"):
            bounded_json(b'{"a":[1,2,3]}',Limits(nodes=4))

    def test_generated_bounded_valid_inputs(self):
        # Reproducible properties for 500 benign multilingual payloads.
        rng = random.Random(20261130)
        for _ in range(500):
            data={"n":rng.randrange(0,100000), "items":[rng.randrange(20) for _ in range(rng.randrange(20))], "note":"洗衣"*rng.randrange(50)}
            raw=json.dumps(data,ensure_ascii=False).encode()
            self.assertEqual(bounded_json(raw),data)

    def test_generated_depth_boundary(self):
        for depth in range(1,17):
            bounded_json(("["*depth+"0"+"]"*depth).encode())
        for depth in range(17,50):
            with self.assertRaises(Rejected):
                bounded_json(("["*depth+"0"+"]"*depth).encode())


BAD_INPUTS = {
    "duplicate_key": b'{"tenant":"a","tenant":"b"}',
    "nested_duplicate": b'{"x":{"amount":1,"amount":2}}',
    "float": b'{"amount":1.0}',
    "exponent": b'{"amount":1e3}',
    "nan": b'{"x":NaN}',
    "infinity": b'{"x":Infinity}',
    "integer_overflow": b'9007199254740992',
    "negative_integer_overflow": b'-9007199254740992',
    "huge_integer": b'9'*10000,
    "huge_body": b' '*65537,
    "huge_string": json.dumps("x"*4097).encode(),
    "huge_array": json.dumps([0]*101).encode(),
    "huge_object": json.dumps({str(i):i for i in range(65)}).encode(),
    "bad_utf8": b'"\xff"',
    "surrogate": br'"\ud800"',
    "nul": br'"\u0000"',
    "syntax": b'{"x":1',
    "trailing_object": b'{} {}',
    "bom": b'\xef\xbb\xbf{}',
}


def make_input_case(raw):
    def test(self):
        with self.assertRaises(Rejected):
            bounded_json(raw)
    return test


for name, raw in BAD_INPUTS.items():
    setattr(InputTests,"test_reject_"+name,make_input_case(raw))


class AuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.ctx=Context("alice","tenant_a",frozenset({"site_a"}),
                         frozenset({"device.command","order.read.own"}),3,NOW+60,NOW-30)
        self.res=Resource("tenant_a","site_a","alice")

    def test_valid_scoped_action(self):
        self.assertTrue(authorize(self.ctx,"device.command",self.res,NOW,3))

    def test_other_tenant(self):
        with self.assertRaises(Rejected): authorize(self.ctx,"device.command",replace(self.res,tenant="tenant_b"),NOW,3)

    def test_other_store(self):
        with self.assertRaises(Rejected): authorize(self.ctx,"device.command",replace(self.res,site="site_b"),NOW,3)

    def test_other_customer(self):
        with self.assertRaises(Rejected): authorize(self.ctx,"order.read.own",replace(self.res,owner="bob"),NOW,3)

    def test_revoked_session(self):
        with self.assertRaises(Rejected): authorize(self.ctx,"device.command",self.res,NOW,4)

    def test_expiry_boundary(self):
        with self.assertRaises(Rejected): authorize(replace(self.ctx,expires_at=NOW),"device.command",self.res,NOW,3)

    def test_no_mfa(self):
        with self.assertRaises(Rejected): authorize(replace(self.ctx,mfa_at=None),"device.command",self.res,NOW,3)

    def test_stale_mfa(self):
        with self.assertRaises(Rejected): authorize(replace(self.ctx,mfa_at=NOW-301),"device.command",self.res,NOW,3)

    def test_future_mfa(self):
        with self.assertRaises(Rejected): authorize(replace(self.ctx,mfa_at=NOW+1),"device.command",self.res,NOW,3)

    def test_undeclared_permission(self):
        with self.assertRaises(Rejected): authorize(self.ctx,"payout.change",self.res,NOW,3)

    def test_unknown_action(self):
        with self.assertRaises(Rejected): authorize(replace(self.ctx,permissions=frozenset({"root"})),"root",self.res,NOW,3)

    def test_malformed_action_is_controlled_rejection(self):
        with self.assertRaises(Rejected): authorize(self.ctx,[],self.res,NOW,3)


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=str(Path(self.tmp.name)/"demo.sqlite")
        self.gate=CommandGate(self.path)
        self.gate.enroll_for_demo("machine_a","tenant_a","site_a")
        self.private=Ed25519PrivateKey.generate()
        self.keys={"key_a":VerificationKey(self.private.public_key(),"tenant_a","site_a",frozenset({"machine_a"}),NOW-3600,NOW+3600)}
        self.command={"version":1,"tenant_id":"tenant_a","site_id":"site_a","device_id":"machine_a",
                      "command_id":"command_1","run_id":"run_1","authorization_id":"auth_1",
                      "epoch":7,"sequence":1,"state_version":1,"issued_at":NOW,"expires_at":NOW+20,
                      "program_id":"standard","action":"start"}

    def tearDown(self):
        self.gate.close()
        self.tmp.cleanup()

    def signed(self,changes=None):
        data=dict(self.command)
        data.update(changes or {})
        raw=json.dumps(data,separators=(",",":"),sort_keys=True).encode()
        return raw,self.private.sign(DOMAIN+raw)

    def admit(self,changes=None,**kwargs):
        raw,sig=self.signed(changes)
        return self.gate.admit(raw,"key_a",sig,lambda:self.keys,lambda:NOW,clock_trusted=kwargs.get("clock_trusted",True))

    def test_accepted_is_not_executed(self):
        result=self.admit()
        self.assertTrue(result.new_reservation)
        self.assertEqual(result.state,"reserved_not_executed")

    def test_identical_replay_does_not_reauthorize(self):
        self.admit()
        self.assertFalse(self.admit().new_reservation)
        self.assertEqual(self.gate.db.execute("SELECT COUNT(*) FROM command").fetchone()[0],1)

    def test_same_key_changed_payload(self):
        self.admit()
        with self.assertRaisesRegex(Rejected,"IDEMPOTENCY_CONFLICT"):
            self.admit({"authorization_id":"auth_2"})

    def test_tampered_signed_bytes(self):
        raw,sig=self.signed()
        with self.assertRaisesRegex(Rejected,"INVALID_SIGNATURE"):
            self.gate.admit(raw+b" ","key_a",sig,lambda:self.keys,lambda:NOW,clock_trusted=True)

    def test_bad_signature(self):
        raw,_=self.signed()
        with self.assertRaises(Rejected): self.gate.admit(raw,"key_a",b"0"*64,lambda:self.keys,lambda:NOW,clock_trusted=True)

    def test_revoked_key(self):
        self.keys["key_a"]=replace(self.keys["key_a"],revoked=True)
        with self.assertRaisesRegex(Rejected,"KEY_NOT_ACTIVE"): self.admit()

    def test_expired_key(self):
        self.keys["key_a"]=replace(self.keys["key_a"],expires_at=NOW)
        with self.assertRaisesRegex(Rejected,"KEY_NOT_ACTIVE"): self.admit()

    def test_unknown_key(self):
        raw,sig=self.signed()
        with self.assertRaisesRegex(Rejected,"KEY_NOT_ACTIVE"):
            self.gate.admit(raw,"key_b",sig,lambda:self.keys,lambda:NOW,clock_trusted=True)

    def test_unknown_clock(self):
        with self.assertRaisesRegex(Rejected,"CLOCK_UNTRUSTED"): self.admit(clock_trusted=False)

    def test_restart_is_unknown_and_no_new_authorization(self):
        self.admit()
        self.gate.mark_restart_unknown("machine_a")
        replay=self.admit()
        self.assertFalse(replay.new_reservation)
        self.assertEqual(replay.state,"execution_unknown")
        with self.assertRaisesRegex(Rejected,"DEVICE_NOT_IDLE"):
            self.admit({"command_id":"command_2","run_id":"run_2","sequence":2,"state_version":2})

    def test_reopen_database_preserves_dedup(self):
        self.admit()
        self.gate.close()
        self.gate=CommandGate(self.path)
        self.assertFalse(self.admit().new_reservation)

    def test_parallel_conflicting_starts_only_one_reserves(self):
        def job(i):
            gate=CommandGate(self.path)
            try:
                raw,sig=self.signed({"command_id":f"cmd_{i}","run_id":f"run_{i}"})
                return gate.admit(raw,"key_a",sig,lambda:self.keys,lambda:NOW,clock_trusted=True).new_reservation
            except Rejected:
                return False
            finally:
                gate.close()
        with ThreadPoolExecutor(max_workers=8) as pool:
            accepted=list(pool.map(job,range(16)))
        self.assertEqual(sum(accepted),1)

    def test_denied_request_does_not_mutate_state(self):
        with self.assertRaises(Rejected): self.admit({"epoch":6})
        self.assertEqual(self.gate.db.execute("SELECT mode,seq,version FROM device").fetchone(),("idle",0,1))
        self.assertEqual(self.gate.db.execute("SELECT COUNT(*) FROM command").fetchone()[0],0)

    def test_existing_enrollment_not_overwritten(self):
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            self.gate.enroll_for_demo("machine_a","tenant_b","site_b",epoch=0)

    def test_invalid_key_time_configuration(self):
        with self.assertRaises(Rejected): replace(self.keys["key_a"],expires_at=True)

    def test_invalid_key_scope_configuration(self):
        with self.assertRaises(Rejected): replace(self.keys["key_a"],devices=frozenset({"*"}))

    def _wait_for_lock_then_change(self, change):
        ready,go,waiting=threading.Event(),threading.Event(),threading.Event()
        current=[NOW]
        raw,sig=self.signed()
        def work():
            gate=CommandGate(self.path)
            try:
                gate.db.set_trace_callback(lambda sql: waiting.set() if sql=="BEGIN IMMEDIATE" else None)
                ready.set()
                if not go.wait(2): raise RuntimeError("test coordination timeout")
                return gate.admit(raw,"key_a",sig,lambda:self.keys,lambda:current[0],clock_trusted=True)
            finally: gate.close()
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(work)
            self.assertTrue(ready.wait(2))
            self.gate.db.execute("BEGIN IMMEDIATE")
            try:
                go.set()
                self.assertTrue(waiting.wait(2))
                change(current)
            finally: self.gate.db.execute("ROLLBACK")
            with self.assertRaises(Rejected): future.result(timeout=3)
        self.assertEqual(self.gate.db.execute("SELECT COUNT(*) FROM command").fetchone()[0],0)

    def test_expiry_while_waiting_for_database_lock(self):
        self._wait_for_lock_then_change(lambda clock: clock.__setitem__(0,NOW+20))

    def test_key_revocation_while_waiting_for_database_lock(self):
        def revoke(_): self.keys["key_a"]=replace(self.keys["key_a"],revoked=True)
        self._wait_for_lock_then_change(revoke)

    def test_expiry_before_commit_rolls_back_reservation(self):
        ticks=iter([NOW,NOW,NOW+20])
        raw,sig=self.signed()
        with self.assertRaisesRegex(Rejected,"COMMAND_TIME"):
            self.gate.admit(raw,"key_a",sig,lambda:self.keys,lambda:next(ticks),clock_trusted=True)
        self.assertEqual(self.gate.db.execute("SELECT COUNT(*) FROM command").fetchone()[0],0)
        self.assertEqual(self.gate.db.execute("SELECT mode,seq,version FROM device").fetchone(),("idle",0,1))

    def test_revocation_before_commit_rolls_back_reservation(self):
        calls=[0]
        def registry():
            calls[0]+=1
            if calls[0]==3: self.keys["key_a"]=replace(self.keys["key_a"],revoked=True)
            return self.keys
        raw,sig=self.signed()
        with self.assertRaisesRegex(Rejected,"KEY_NOT_ACTIVE"):
            self.gate.admit(raw,"key_a",sig,registry,lambda:NOW,clock_trusted=True)
        self.assertEqual(self.gate.db.execute("SELECT COUNT(*) FROM command").fetchone()[0],0)


BAD_COMMANDS={
    "wrong_tenant":{"tenant_id":"tenant_b"},
    "wrong_site":{"site_id":"site_b"},
    "wrong_machine":{"device_id":"machine_b"},
    "old_epoch":{"epoch":6},
    "ungranted_new_epoch":{"epoch":8},
    "stale_sequence":{"sequence":0},
    "stale_state":{"state_version":0},
    "expired":{"issued_at":NOW-20,"expires_at":NOW},
    "future_issued":{"issued_at":NOW+1},
    "overlong_ttl":{"expires_at":NOW+31},
    "boolean_epoch":{"epoch":True},
    "unknown_program":{"program_id":"unsafe_program"},
    "unlock_action":{"action":"unlock"},
    "new_protocol":{"version":2},
    "extra_field":{"bypass_interlock":True},
    "newline_identifier":{"device_id":"machine_a\n"},
}


def make_command_case(changes):
    def test(self):
        with self.assertRaises(Rejected): self.admit(changes)
    return test


for name,changes in BAD_COMMANDS.items():
    setattr(CommandTests,"test_reject_"+name,make_command_case(changes))


if __name__ == "__main__":
    unittest.main(verbosity=2)
