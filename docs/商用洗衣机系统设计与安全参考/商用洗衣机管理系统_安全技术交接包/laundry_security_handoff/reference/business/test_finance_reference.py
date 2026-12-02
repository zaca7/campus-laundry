"""Local DEMO model checks. No network, provider credentials, or real customer data."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import sqlite3
import unittest

from finance_reference import FinanceReference, Limits, Rejected, Scope, validate_balanced_journal


class FinanceSafetyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory(prefix="laundry_finance_demo_")
        self.path=str(Path(self.tmp.name)/"demo.sqlite")
        self.clock_now=100
        self.db=FinanceReference(self.path,Limits(max_minor=1_000_000,max_quantity=1000),
                                 provider_account="DEMO_PROVIDER:SANDBOX:MERCHANT1",clock=lambda:self.clock_now)
        self.scope=Scope("DEMO_TENANT","DEMO_CUSTOMER","DEMO_ISSUER","wash_cycle")
        self.cash=Scope("DEMO_TENANT","DEMO_CUSTOMER","DEMO_ISSUER","CNY")

    def tearDown(self):
        self.tmp.cleanup()

    def parallel(self,count,fn):
        barrier=Barrier(count)
        def work(i):
            barrier.wait(timeout=10)
            try:
                return ("ok",fn(i))
            except Rejected as e:
                return ("rejected",str(e))
        with ThreadPoolExecutor(max_workers=count) as pool:
            return list(pool.map(work,range(count)))

    def test_last_credit_concurrent_reservation(self):
        self.db.grant(self.scope,"LOT1",1,"SUB1:PERIOD1:WASH")
        results=self.parallel(20,lambda i:self.db.reserve(self.scope,"LOT1",1,f"H{i}"))
        self.assertEqual(sum(s=="ok" for s,_ in results),1)
        snap=self.db.lot_snapshot(self.scope,"LOT1")
        self.assertEqual((snap["available"],snap["held"],snap["consumed"]),(0,1,0))

    def test_duplicate_grant_and_same_period_mismatch(self):
        self.db.grant(self.scope,"LOT1",8,"SUB1:PERIOD1:WASH")
        self.db.grant(self.scope,"LOT1",8,"SUB1:PERIOD1:WASH")
        with self.assertRaises(Rejected):
            self.db.grant(self.scope,"LOT2",8,"SUB1:PERIOD1:WASH")
        self.assertEqual(self.db.lot_snapshot(self.scope,"LOT1")["granted"],8)

    def test_concurrent_same_hold_is_one_effect(self):
        self.db.grant(self.scope,"LOT1",10,"GRANT1")
        results=self.parallel(20,lambda _:self.db.reserve(self.scope,"LOT1",1,"H1"))
        self.assertTrue(all(s=="ok" for s,_ in results))
        self.assertEqual(self.db.lot_snapshot(self.scope,"LOT1")["held"],1)

    def test_changed_idempotent_payload_rejected(self):
        self.db.grant(self.scope,"LOT1",10,"GRANT1")
        self.db.reserve(self.scope,"LOT1",1,"H1")
        with self.assertRaises(Rejected):self.db.reserve(self.scope,"LOT1",2,"H1")
        self.assertEqual(self.db.lot_snapshot(self.scope,"LOT1")["available"],9)

    def test_negative_boolean_float_and_excess_amounts(self):
        for value in (-1,0,True,1.0,1e50,1001):
            with self.subTest(value=value):
                with self.assertRaises(Rejected):self.db.grant(self.scope,"LOT1",value,"BAD")
        self.db.grant(self.scope,"LOT1",1000,"BOUNDARY")
        self.assertEqual(self.db.lot_snapshot(self.scope,"LOT1")["granted"],1000)

    def test_cross_tenant_owner_issuer_and_unit_rejected(self):
        self.db.grant(self.scope,"LOT1",8,"GRANT1")
        for scope in (
            Scope("OTHER","DEMO_CUSTOMER","DEMO_ISSUER","wash_cycle"),
            Scope("DEMO_TENANT","OTHER","DEMO_ISSUER","wash_cycle"),
            Scope("DEMO_TENANT","DEMO_CUSTOMER","OTHER","wash_cycle"),
            Scope("DEMO_TENANT","DEMO_CUSTOMER","DEMO_ISSUER","dryer_second"),
        ):
            with self.subTest(scope=scope):
                with self.assertRaises(Rejected):self.db.reserve(scope,"LOT1",1,"ATTACK")
        self.assertEqual(self.db.lot_snapshot(self.scope,"LOT1")["available"],8)

    def test_hold_terminality_and_conservation(self):
        self.db.grant(self.scope,"LOT1",8,"GRANT1")
        self.db.reserve(self.scope,"LOT1",3,"H1")
        self.db.finish_hold(self.scope,"H1","consumed")
        self.db.finish_hold(self.scope,"H1","consumed")
        with self.assertRaises(Rejected):self.db.finish_hold(self.scope,"H1","released")
        self.db.reserve(self.scope,"LOT1",2,"H2")
        self.db.finish_hold(self.scope,"H2","released")
        snap=self.db.lot_snapshot(self.scope,"LOT1")
        self.assertEqual((snap["available"],snap["held"],snap["consumed"]),(5,0,3))
        self.assertEqual(snap["granted"],snap["available"]+snap["held"]+snap["consumed"])

    def test_rolled_back_constraint_failure_does_not_debit(self):
        self.db.grant(self.scope,"LOT1",2,"GRANT1")
        self.db.reserve(self.scope,"LOT1",1,"H1")
        # Force a failure after a local update inside the same transaction.
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.transaction() as conn:
                conn.execute("UPDATE lots SET available=available-1,held=held+1 WHERE tenant=? AND lot=?",
                             (self.scope.tenant,"LOT1"))
                conn.execute("INSERT INTO holds VALUES(?,?,?,?, 'held')",
                             (self.scope.tenant,"H1","LOT1",1))
        snap=self.db.lot_snapshot(self.scope,"LOT1")
        self.assertEqual((snap["available"],snap["held"]),(1,1))

    def test_data_persists_across_connection_and_restart(self):
        self.db.grant(self.scope,"LOT1",8,"GRANT1")
        self.db.reserve(self.scope,"LOT1",1,"H1")
        restarted=FinanceReference(self.path,self.db.limits,provider_account=self.db.provider_account,
                                    clock=lambda:self.clock_now)
        restarted.reserve(self.scope,"LOT1",1,"H1")
        self.assertEqual(restarted.lot_snapshot(self.scope,"LOT1")["available"],7)

    def test_concurrent_refunds_reserve_capacity(self):
        self.db.record_capture(self.cash,"P1",1000)
        results=self.parallel(10,lambda i:self.db.authorize_refund(self.cash,"P1",f"R{i}",400))
        self.assertEqual(sum(s=="ok" for s,_ in results),2)
        snap=self.db.payment_snapshot(self.cash,"P1")
        self.assertEqual((snap["refund_reserved"],snap["available_to_refund"]),(800,200))

    def test_duplicate_refund_completion_only_once(self):
        self.db.record_capture(self.cash,"P1",1000)
        self.db.authorize_refund(self.cash,"P1","R1",600)
        self.db.record_refund_complete(self.cash,"R1","PROVIDER_R1")
        self.db.record_refund_complete(self.cash,"R1","PROVIDER_R1")
        snap=self.db.payment_snapshot(self.cash,"P1")
        self.assertEqual((snap["refunded"],snap["refund_reserved"]),(600,0))

    def test_dispute_then_refund_blocks_new_exposure(self):
        self.db.record_capture(self.cash,"P1",1000)
        self.db.record_dispute_debit(self.cash,"P1","D1",1000)
        self.db.record_dispute_debit(self.cash,"P1","D1",1000)
        with self.assertRaises(Rejected):self.db.authorize_refund(self.cash,"P1","R1",1)
        self.assertEqual(self.db.payment_snapshot(self.cash,"P1")["disputed"],1000)

    def test_late_actual_refund_after_dispute_preserves_loss(self):
        self.db.record_capture(self.cash,"P1",1000)
        self.db.authorize_refund(self.cash,"P1","R1",1000)
        self.db.record_dispute_debit(self.cash,"P1","D1",1000)
        self.db.record_refund_complete(self.cash,"R1","PROVIDER_R1")
        snap=self.db.payment_snapshot(self.cash,"P1")
        self.assertEqual((snap["refunded"],snap["disputed"],snap["excess_cash_outflow"]),(1000,1000,1000))
        self.assertEqual(snap["available_to_refund"],0)
        with self.assertRaises(Rejected):self.db.authorize_refund(self.cash,"P1","R2",1)

    def test_wrong_currency_cannot_refund(self):
        self.db.record_capture(self.cash,"P1",1000)
        wrong=Scope(self.cash.tenant,self.cash.owner,self.cash.issuer,"USD")
        with self.assertRaises(Rejected):self.db.authorize_refund(wrong,"P1","R1",100)
        self.assertEqual(self.db.payment_snapshot(self.cash,"P1")["refund_reserved"],0)

    def test_journal_balances_per_entity_currency(self):
        base={"tenant":"DEMO_TENANT","issuer":"DEMO_ISSUER","currency":"CNY"}
        debit=dict(base,account="CHANNEL_RECEIVABLE",side="debit",amount=1000)
        credit=dict(base,account="PREPAID_LIABILITY",side="credit",amount=1000)
        self.assertTrue(validate_balanced_journal([debit,credit],10000))
        for mutated in (dict(credit,issuer="OTHER"),dict(credit,currency="USD"),dict(credit,amount=999)):
            with self.subTest(mutated=mutated):
                with self.assertRaises(Rejected):validate_balanced_journal([debit,mutated],10000)

    def test_cancel_before_claim_prevents_local_dispatch(self):
        self.db.create_subscription(self.scope,"S1")
        self.db.prepare_cycle(self.scope,"S1","P1")
        result=self.db.cancel_renewal(self.scope,"S1")
        self.assertEqual(result["claimed_operations_may_settle"],0)
        with self.assertRaises(Rejected):self.db.claim_cycle_for_external_send(self.scope,"S1","P1")
        with self.assertRaises(Rejected):self.db.prepare_cycle(self.scope,"S1","P2")

    def test_cancel_after_claim_reports_possible_external_race(self):
        self.db.create_subscription(self.scope,"S1")
        self.db.prepare_cycle(self.scope,"S1","P1")
        self.db.claim_cycle_for_external_send(self.scope,"S1","P1")
        result=self.db.cancel_renewal(self.scope,"S1")
        self.assertEqual(result["claimed_operations_may_settle"],1)
        with self.assertRaises(Rejected):self.db.claim_cycle_for_external_send(self.scope,"S1","P1")

    def test_duplicate_cycle_claim_only_once(self):
        self.db.create_subscription(self.scope,"S1")
        self.db.prepare_cycle(self.scope,"S1","P1")
        self.db.prepare_cycle(self.scope,"S1","P1")
        results=self.parallel(10,lambda _:self.db.claim_cycle_for_external_send(self.scope,"S1","P1"))
        self.assertEqual(sum(s=="ok" for s,_ in results),1)

    def action(self):
        return {"tenant":"DEMO_TENANT","issuer":"DEMO_ISSUER","currency":"CNY",
                "amount_minor":1000,"beneficiary":"DEMO_BANK_ACCOUNT","operation":"payout","version":"V1"}

    def test_self_approval_and_expired_approval_rejected(self):
        with self.assertRaises(Rejected):
            self.db.approve_action("DEMO_TENANT","A1","PERSON1","PERSON1",self.action(),200)
        self.db.approve_action("DEMO_TENANT","A1","PERSON1","PERSON2",self.action(),200)
        self.clock_now=200
        with self.assertRaises(Rejected):self.db.consume_approval("DEMO_TENANT","A1",self.action())

    def test_approval_binds_fields_and_is_single_use(self):
        action=self.action()
        self.db.approve_action("DEMO_TENANT","A1","PERSON1","PERSON2",action,200)
        self.clock_now=150
        for mutation in (dict(action,amount_minor=1001),dict(action,beneficiary="ATTACKER"),dict(action,version="V2")):
            with self.subTest(mutation=mutation):
                with self.assertRaises(Rejected):self.db.consume_approval("DEMO_TENANT","A1",mutation)
        self.assertTrue(self.db.consume_approval("DEMO_TENANT","A1",action)["consumed"])
        with self.assertRaises(Rejected):self.db.consume_approval("DEMO_TENANT","A1",action)

    def test_renewal_operation_id_has_unambiguous_scope(self):
        ids=[]
        for subscription,cycle in (("a:b","c"),("a","b:c")):
            self.db.create_subscription(self.scope,subscription)
            self.db.prepare_cycle(self.scope,subscription,cycle)
            ids.append(self.db.claim_cycle_for_external_send(self.scope,subscription,cycle)["operation_id"])
        other=Scope("OTHER_TENANT",self.scope.owner,self.scope.issuer,self.scope.unit)
        self.db.create_subscription(other,"a:b")
        self.db.prepare_cycle(other,"a:b","c")
        ids.append(self.db.claim_cycle_for_external_send(other,"a:b","c")["operation_id"])
        self.assertEqual(len(set(ids)),3)

    def test_approval_expiry_rechecked_after_waiting_for_lock(self):
        action=self.action()
        self.db.approve_action("DEMO_TENANT","A1","PERSON1","PERSON2",action,200)
        conn=self.db.connect()
        conn.execute("BEGIN IMMEDIATE")
        entered=Event()
        def work():
            entered.set()
            return self.db.consume_approval("DEMO_TENANT","A1",action)
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future=pool.submit(work)
                self.assertTrue(entered.wait(timeout=2))
                self.clock_now=200
                conn.rollback()
                with self.assertRaises(Rejected):future.result(timeout=5)
        finally:
            conn.close()

    def test_malformed_journal_rows_fail_as_controlled_rejection(self):
        for row in (None,[],False,"not-a-row",["tenant"]):
            with self.subTest(row=row):
                with self.assertRaises(Rejected):validate_balanced_journal([row,row],10000)

    def test_approval_expiry_at_final_check_rolls_back_consumption(self):
        action=self.action()
        self.db.approve_action("DEMO_TENANT","A1","PERSON1","PERSON2",action,200)
        ticks=iter([150,200])
        self.db.clock=lambda:next(ticks)
        with self.assertRaises(Rejected):self.db.consume_approval("DEMO_TENANT","A1",action)
        self.db.clock=lambda:150
        self.assertTrue(self.db.consume_approval("DEMO_TENANT","A1",action)["consumed"])

    def test_provider_refund_object_cannot_bind_two_refunds(self):
        self.db.record_capture(self.cash,"P1",1000)
        self.db.authorize_refund(self.cash,"P1","R1",500)
        self.db.authorize_refund(self.cash,"P1","R2",500)
        self.db.record_refund_complete(self.cash,"R1","PROVIDER_REFUND1")
        with self.assertRaises(Rejected):
            self.db.record_refund_complete(self.cash,"R2","PROVIDER_REFUND1")
        snap=self.db.payment_snapshot(self.cash,"P1")
        self.assertEqual((snap["refunded"],snap["refund_reserved"]),(500,500))

    def test_provider_namespace_cannot_reuse_other_account_payment(self):
        self.db.record_capture(self.cash,"P1",1000)
        other=FinanceReference(self.path,self.db.limits,provider_account="OTHER:SANDBOX:MERCHANT",
                                clock=lambda:self.clock_now)
        with self.assertRaises(Rejected):other.authorize_refund(self.cash,"P1","R1",100)
        self.assertEqual(self.db.payment_snapshot(self.cash,"P1")["refund_reserved"],0)


if __name__=="__main__":
    unittest.main(verbosity=2)
