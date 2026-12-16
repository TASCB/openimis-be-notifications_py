from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from notifications.adapters import tasaf_payment


class MuseEventAdapterTest(SimpleTestCase):
    def test_withdrawn_payees_reuse_the_rejection_type(self):
        paylist = SimpleNamespace(uuid='p-1', muse_msg_id='TMAC4FA5E22D9A01',
                                  muse_batch_reference='TP261009-AC4FA5E2')
        with mock.patch.object(tasaf_payment, 'NotificationService') as service:
            tasaf_payment.on_muse_event(paylist=paylist, event='payees_withdrawn',
                                        withdrawn=4, kept=1, needs_review=0, description='x')
        code = service.return_value.notify.call_args.args[0]
        kwargs = service.return_value.notify.call_args.kwargs
        self.assertEqual(code, 'payment.muse.batch_rejected')
        self.assertEqual(kwargs['subject'], 'TP261009-AC4FA5E2: 4 payee(s) moved to Case Management')
        self.assertIn('1 kept for the resend, 0 need review', kwargs['body'])
        self.assertTrue(kwargs['group_key'].endswith(':WITHDRAWN'))


class DisbursementEventAdapterTest(SimpleTestCase):
    def _event(self, event):
        disbursement = SimpleNamespace(id='d-1', code='DSB-20261216-212694')
        with mock.patch.object(tasaf_payment, 'NotificationService') as service:
            tasaf_payment.on_disbursement_event(disbursement=disbursement, event=event, paylists=5)
        return service.return_value.notify.call_args

    def test_signed_disbursement_asks_the_disbursement_manager_to_release(self):
        call = self._event('approved')
        self.assertEqual(call.args[0], 'payment.disbursement.signed')
        self.assertEqual(call.kwargs['subject'], 'Disbursement DSB-20261216-212694 is signed: release its 5 paylist(s)')

    def test_released_disbursement_tells_the_submitter_how_many_paylists_wait(self):
        call = self._event('released')
        self.assertEqual(call.args[0], 'payment.disbursement.approved')
        self.assertEqual(call.kwargs['subject'],
                         'Disbursement DSB-20261216-212694 is released: 5 paylist(s) ready to submit to MUSE')
        self.assertEqual(call.kwargs['target_route'], '/tasafPayment/paylists')

    def test_other_events_send_nothing(self):
        with mock.patch.object(tasaf_payment, 'NotificationService') as service:
            tasaf_payment.on_disbursement_event(disbursement=SimpleNamespace(id='d-1', code='x'), event='returned')
        service.return_value.notify.assert_not_called()


class VerificationEventAdapterTest(SimpleTestCase):
    def _notify(self, status, reason=None):
        district = SimpleNamespace(id=7, parent=None)
        village = SimpleNamespace(id=9, parent=district)
        group = SimpleNamespace(id='g-1', code='P3-020109102-03763487', location=village)
        account = SimpleNamespace(uuid='a-1', fsp_name='Equity Bank', group_beneficiary=SimpleNamespace(group=group),
                                  json_ext={'verification_sent': {'sent_at': 'T1', 'after_change': True}})
        with mock.patch.object(tasaf_payment, 'NotificationService') as service:
            tasaf_payment.on_verification_event(account=account, status=status, failure_reason=reason)
        return service.return_value.notify.call_args

    def test_officers_of_the_district_hear_a_failure_and_why(self):
        from tasaf_payment.models import VerificationStatus
        call = self._notify(VerificationStatus.FAILED, 'Account closed')
        self.assertEqual(call.args[0], 'case.payment_account.verified')
        self.assertEqual(call.kwargs['subject'], 'Equity Bank account for household P3-020109102-03763487 failed verification')
        self.assertEqual(call.kwargs['body'], 'Account closed')
        self.assertEqual(call.kwargs['location_ids'], [9, 7])
        self.assertEqual(call.kwargs['target_route'], '/groups/group/g-1')

    def test_a_verified_account_carries_no_reason(self):
        from tasaf_payment.models import VerificationStatus
        call = self._notify(VerificationStatus.VERIFIED, 'stale text')
        self.assertTrue(call.kwargs['subject'].endswith(' verified'))
        self.assertEqual(call.kwargs['body'], '')


class AccountsWithdrawnAdapterTest(SimpleTestCase):
    def test_one_message_per_district_with_the_reasons(self):
        region = SimpleNamespace(id=1, name='Arusha', type='R')
        meru = SimpleNamespace(id=7, name='Meru', type='D')
        moshi = SimpleNamespace(id=8, name='Moshi', type='D')

        def account(pk, code):
            return SimpleNamespace(id=pk, json_ext={'verification_withdrawn': {'code': code, 'at': 'T1'}})

        accounts = [account(1, 'PROVIDER_MISMATCH'), account(2, 'PROVIDER_MISMATCH'),
                    account(3, 'INVALID_MOBILE'), account(4, 'PROVIDER_MISMATCH')]
        chains = {1: [meru, region], 2: [meru, region], 3: [meru, region], 4: [moshi, region]}
        with mock.patch.object(tasaf_payment, '_district_chains', return_value=chains), \
                mock.patch.object(tasaf_payment, 'NotificationService') as service:
            tasaf_payment.on_accounts_withdrawn(accounts=accounts, user=None)
        calls = {c.kwargs['location_ids'][0]: c for c in service.return_value.notify.call_args_list}
        self.assertEqual(set(calls), {7, 8})
        meru_call = calls[7]
        self.assertEqual(meru_call.args[0], 'case.account.withdrawn')
        self.assertEqual(meru_call.kwargs['subject'], '3 payment account(s) in Meru were not sent to GePG')
        self.assertTrue(meru_call.kwargs['body'].startswith("2 number and provider don't match; 1 invalid mobile number."))
        self.assertEqual(meru_call.kwargs['location_ids'], [7, 1])
        self.assertEqual(meru_call.kwargs['target_route'], '/caseManagement/accountCorrections?reason=WITHDRAWN')
        self.assertEqual(meru_call.kwargs['group_key'], 'gepg.withdrawn:T1:7')


class GepgAnsweredAdapterTest(SimpleTestCase):
    def test_the_answer_counts_go_in_the_subject(self):
        request = SimpleNamespace(acc_verif_id='TV2026102209', fsp_code='MPESA')
        with mock.patch.object(tasaf_payment, 'NotificationService') as service:
            tasaf_payment.on_gepg_answered(request=request, counts={'VERIFIED': 3, 'FAILED': 1, 'PENDING': 2})
        call = service.return_value.notify.call_args
        self.assertEqual(call.args[0], 'payment.gepg.answered')
        self.assertEqual(call.kwargs['subject'], 'GePG answered TV2026102209 (MPESA): 3 verified, 1 failed, 0 need review')
        self.assertEqual(call.kwargs['body'], '2 account(s) still waiting for an answer.')
        self.assertEqual(call.kwargs['target_route'], '/tasafPayment/verificationResults?verification=requests&channel=gepg')

    def test_an_unanswered_request_names_what_to_trace(self):
        request = SimpleNamespace(acc_verif_id='TV2026102714', fsp_code='MPESA', item_count=4,
                                  esb_request_id='f690e0f8')
        with mock.patch.object(tasaf_payment, 'NotificationService') as service:
            tasaf_payment.on_gepg_unanswered(request=request, minutes=30)
        call = service.return_value.notify.call_args
        self.assertEqual(call.args[0], 'payment.gepg.unanswered')
        self.assertEqual(call.kwargs['subject'], 'GePG has not answered TV2026102714 (MPESA) after 30 minutes')
        self.assertIn('f690e0f8', call.kwargs['body'])
        self.assertEqual(call.kwargs['group_key'], 'gepg.unanswered:TV2026102714')



class TipsAdapterTest(SimpleTestCase):
    def test_the_answer_counts_go_in_the_subject(self):
        request = SimpleNamespace(msg_id='TASAF_1', fsp_code='TIGOPESA')
        with mock.patch.object(tasaf_payment, 'NotificationService') as service:
            tasaf_payment.on_tips_answered(request=request, counts={'VERIFIED': 2, 'MANUAL': 1, 'PENDING': 1})
        call = service.return_value.notify.call_args
        self.assertEqual(call.args[0], 'payment.tips.answered')
        self.assertEqual(call.kwargs['subject'], 'TIPS answered TASAF_1 (TIGOPESA): 2 verified, 0 failed, 1 need review')
        self.assertEqual(call.kwargs['body'], '1 account(s) still waiting for an answer.')
        self.assertEqual(call.kwargs['target_route'], '/tasafPayment/verificationResults?verification=requests&channel=tips')

    def test_an_expired_lookup_names_what_to_trace(self):
        request = SimpleNamespace(msg_id='TASAF_2', fsp_code='MPESA', item_count=3, esb_request_id='155f4526')
        with mock.patch.object(tasaf_payment, 'NotificationService') as service:
            tasaf_payment.on_tips_unanswered(request=request, hours=24)
        call = service.return_value.notify.call_args
        self.assertEqual(call.args[0], 'payment.tips.unanswered')
        self.assertEqual(call.kwargs['subject'], 'TIPS did not answer TASAF_2 (MPESA) within 24 hours')
        self.assertIn('155f4526', call.kwargs['body'])

    def test_a_refused_send_says_which_request_and_why(self):
        request = SimpleNamespace(msg_id='TASAF_3', fsp_code='016', item_count=1)
        with mock.patch.object(tasaf_payment, 'NotificationService') as service:
            tasaf_payment.on_verification_send_failed(channel='TIPS', request=request, reason='GovESB refused [802]')
        call = service.return_value.notify.call_args
        self.assertEqual(call.args[0], 'payment.verification.send_failed')
        self.assertEqual(call.kwargs['subject'], 'TIPS request TASAF_3 (016) was not sent')
        self.assertIn('[802]', call.kwargs['body'])
        self.assertEqual(call.kwargs['target_route'], tasaf_payment.TIPS_REQUESTS_ROUTE)

class WithdrawalEventAdapterTest(SimpleTestCase):
    def notices(self, event, **kw):
        with mock.patch.object(tasaf_payment, 'NotificationService') as service:
            tasaf_payment.on_withdrawal_event(event=event, user='pct1', **kw)
        return [(c.args[0], c.kwargs) for c in service.return_value.notify.call_args_list]

    def test_a_clean_send_gives_one_received_notice(self):
        notices = self.notices('sent', run='R1', received=2, rejected=0, waiting=0, failed=0)
        self.assertEqual([code for code, _ in notices], ['payment.muse.withdrawal_received'])
        self.assertEqual(notices[0][1]['subject'], 'MUSE accepted 2 unapplied withdrawal(s)')
        self.assertEqual((notices[0][1]['actor'], notices[0][1]['group_key']), ('pct1', 'withdraw:R1:RECEIVED'))

    def test_refused_and_unsent_payees_give_a_warning_with_the_reasons(self):
        notices = self.notices('sent', run='R2', received=1, rejected=1, waiting=0, failed=1,
                               reason='service not configured on MUSE', error='GovESB failed')
        codes = [code for code, _ in notices]
        self.assertEqual(codes, ['payment.muse.withdrawal_received', 'payment.muse.withdrawal_problem'])
        body = notices[1][1]['body']
        self.assertIn('1 refused by MUSE: service not configured on MUSE', body)
        self.assertIn('1 not sent (GovESB failed)', body)

    def test_payees_without_a_reference_are_reported(self):
        (code, kwargs), = self.notices('sent', run='R4', received=0, rejected=0, waiting=0, failed=0, skipped=1)
        self.assertEqual(code, 'payment.muse.withdrawal_problem')
        self.assertIn('1 without a payment reference', kwargs['body'])

    def test_only_waiting_payees_give_no_notice_yet(self):
        self.assertEqual(self.notices('sent', run='R3', received=0, rejected=0, waiting=2, failed=0), [])

    def test_a_late_refusal_names_the_payment(self):
        (code, kwargs), = self.notices('answered', msg_id='TW1', status='REJECTED', reason='Bad reference',
                                       references=['XP231001200045'])
        self.assertEqual(code, 'payment.muse.withdrawal_problem')
        self.assertEqual(kwargs['subject'], 'MUSE refused the withdrawal of XP231001200045')

    def test_unanswered_payees_list_the_message_ids(self):
        (code, kwargs), = self.notices('unanswered', run='S1', count=1, minutes=30, msg_ids=['TW1'])
        self.assertEqual(kwargs['subject'], 'MUSE has not answered 1 unapplied withdrawal(s) after 30 minutes')
        self.assertIn('TW1', kwargs['body'])
