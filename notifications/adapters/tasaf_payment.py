"""tasaf_payment MUSE events (tasaf_payment.events.muse_event) -> payment roles."""
import logging
from datetime import datetime, timezone

from notifications.services import NotificationService

logger = logging.getLogger(__name__)

STATUS_TEXT = {
    'RECEIVED': 'MUSE received',
    'ACCEPTED': 'MUSE accepted',
    'SENT_TO_BANK': 'MUSE sent to the bank / MNO',
    'ACCEPTED_BY_BANK': 'Bank / MNO accepted',
    'PROCESSED_BY_BANK': 'Bank / MNO processed',
}


UNAPPLIED_ROUTE = '/tasafPayment/returnFeedback'


def _label(paylist):
    return paylist.muse_batch_reference or f'paylist {str(paylist.uuid)[:8]}'


def _counts(paylist):
    from django.db.models import Count
    rows = paylist.items.filter(is_deleted=False).values('status').annotate(n=Count('id'))
    return {r['status']: r['n'] for r in rows}


def on_muse_event(sender=None, paylist=None, event=None, status=None, description=None, **kwargs):
    if paylist is None:
        return
    status = str(status or '')
    label = _label(paylist)
    key = f'tasaf.muse:{paylist.uuid}:{paylist.muse_msg_id or ""}'
    common = {'target_route': f'/tasafPayment/paylist/{paylist.uuid}', 'source_ref': str(paylist.uuid)}
    service = NotificationService()

    if event == 'batch_status' and status == 'REJECTED':
        service.notify('payment.muse.batch_rejected', subject=f'MUSE rejected {label}',
                       body=description or '', group_key=f'{key}:REJECTED', **common)
    elif event == 'batch_status' and status in STATUS_TEXT:
        service.notify('payment.muse.batch_status', subject=f'{STATUS_TEXT[status]} {label}',
                       body=description or '', group_key=f'{key}:{status}', **common)
    elif event == 'payees_withdrawn':
        withdrawn, kept, review = (int(kwargs.get(k) or 0) for k in ('withdrawn', 'kept', 'needs_review'))
        service.notify('payment.muse.batch_rejected',
                       subject=f'{label}: {withdrawn} payee(s) moved to Case Management',
                       body=(f'{kept} kept for the resend, {review} need review. '
                             f'Resend the rest from the paylist page.'),
                       group_key=f'{key}:WITHDRAWN', **common)
    elif event == 'withdrawn_lapsed':
        service.notify('payment.muse.batch_rejected',
                       subject=f'{label}: {int(kwargs.get("lapsed") or 0)} returned payee(s) not re-paid by the cycle cut-off',
                       body='They are left unpaid; the payroll goes on to reconciliation.',
                       group_key=f'{key}:LAPSED', **common)
    elif event == 'unapplied':
        service.notify('payment.muse.unapplied',
                       subject=f'Payments on {label} came back unapplied; repay, send to Case or withdraw them',
                       body=f'First reason: {description}' if description else '',
                       group_key=f'{key}:UNAPPLIED',
                       **{**common, 'target_route': UNAPPLIED_ROUTE})
    elif event == 'unapplied_overdue':
        service.notify('payment.muse.unapplied_overdue',
                       subject=f'{int(kwargs.get("count") or 0)} unapplied payment(s) on {label} undecided '
                               f'for more than {int(kwargs.get("days") or 0)} days',
                       body='Repay, send to Case or withdraw them, or they lapse at the cycle cut-off.',
                       group_key=f'{key}:UNAPPLIED_OVERDUE:{datetime.now(tz=timezone.utc):%Y%m%d}',
                       **{**common, 'target_route': UNAPPLIED_ROUTE})
    elif event == 'closed':
        counts = _counts(paylist)
        service.notify('payment.muse.closed', subject=f'{label} closed',
                       body=f"{counts.get('PROCESSED', 0)} paid, {counts.get('UNAPPLIED', 0)} unapplied",
                       group_key=f'{key}:CLOSED', **common)


def on_disbursement_event(sender=None, disbursement=None, event=None, paylists=0, **kwargs):
    if disbursement is None or event not in ('approved', 'released'):
        return
    if event == 'approved':
        NotificationService().notify(
            'payment.disbursement.signed',
            subject=f'Disbursement {disbursement.code} is signed: release its {int(paylists or 0)} paylist(s)',
            body='Check it and release the batches to the E-Payment Officer.',
            target_route='/tasafPayment/paylists',
            source_ref=str(disbursement.id),
            group_key=f'tasaf.disbursement:{disbursement.id}:SIGNED',
        )
        return
    NotificationService().notify(
        'payment.disbursement.approved',
        subject=(f'Disbursement {disbursement.code} is released: '
                 f'{int(paylists or 0)} paylist(s) ready to submit to MUSE'),
        body='Open each Approved paylist and submit it.',
        target_route='/tasafPayment/paylists',
        source_ref=str(disbursement.id),
        group_key=f'tasaf.disbursement:{disbursement.id}:APPROVED',
    )


PRE_AUDIT_ROUTE = '/tasafPayment/workspace?tab=preAudit&preAudit=exceptions&window={cycle}'
PRE_AUDIT_TYPES = {
    'SENT': ('payment.preaudit.sent', '{n} pre-audit finding(s) for {window} sent to PCT for correction',
             'Correct each one and answer it with the evidence attached. The households are not paid until '
             'the auditor accepts.'),
    'CORRECTED': ('payment.preaudit.corrected', 'PCT answered {n} pre-audit finding(s) for {window}',
                  'Review the evidence: accept, send back or exclude.'),
    'SENT_BACK': ('payment.preaudit.sent_back', '{n} pre-audit finding(s) for {window} sent back to PCT',
                  'Read the auditor\'s note and correct them again.'),
    'ACCEPTED': ('payment.preaudit.closed', '{n} pre-audit finding(s) for {window} accepted',
                 'The households can be paid in this window.'),
    'EXCLUDED': ('payment.preaudit.closed', '{n} pre-audit finding(s) for {window} excluded',
                 'The households are not paid in this window.'),
}


def on_pre_audit_event(sender=None, event=None, payment_cycle_id=None, findings=None, recipients=None, **kwargs):
    from payment_cycle.models import PaymentCycle
    if event not in PRE_AUDIT_TYPES or not findings:
        return
    type_code, subject, body = PRE_AUDIT_TYPES[event]
    cycle = PaymentCycle.objects.filter(id=payment_cycle_id).first()
    window = getattr(cycle, 'code', None) or 'the payment window'
    actor = findings[0].user_updated or findings[0].user_created
    NotificationService().notify(
        type_code, subject=subject.format(n=len(findings), window=window), body=body,
        target_route=PRE_AUDIT_ROUTE.format(cycle=payment_cycle_id),
        source_ref=str(payment_cycle_id),
        group_key=f'tasaf.preaudit:{payment_cycle_id}:{event}:{datetime.now(tz=timezone.utc):%Y%m%d%H%M%S}',
        actor=actor, recipients=[u for u in recipients or [] if u != actor] or None,
    )


def on_verification_event(sender=None, account=None, status=None, failure_reason=None, **kwargs):
    from tasaf_payment.models import VerificationStatus
    from notifications.adapters.case_management import HOUSEHOLD_ROUTE, _location_ids

    if account is None:
        return
    group = getattr(getattr(account, 'group_beneficiary', None), 'group', None)
    household = f'household {group.code}' if group is not None else 'a household'
    outcome = {
        VerificationStatus.VERIFIED: 'verified',
        VerificationStatus.FAILED: 'failed verification',
        VerificationStatus.MANUAL: 'needs an HQ review of the name',
    }.get(status, 'came back from verification')
    NotificationService().notify(
        'case.payment_account.verified',
        subject=f'{account.fsp_name} account for {household} {outcome}',
        body='' if status == VerificationStatus.VERIFIED else (failure_reason or ''),
        target_route=HOUSEHOLD_ROUTE.format(id=group.id if group is not None else ''),
        source_ref=str(account.uuid),
        group_key=f'case.verify:{account.uuid}:{(account.json_ext or {}).get("verification_sent", {}).get("sent_at", "")}',
        location_ids=_location_ids(group),
    )


WITHDRAWN_ROUTE = '/caseManagement/accountCorrections?reason=WITHDRAWN'
WITHDRAWN_TEXT = {
    'PROVIDER_MISMATCH': "number and provider don't match",
    'INVALID_MOBILE': 'invalid mobile number',
}


def _district_chains(accounts):
    from location.models import Location
    from tasaf_payment.models import PaymentAccount

    located = dict(PaymentAccount.objects.filter(id__in=[a.id for a in accounts])
                   .values_list('id', 'group_beneficiary__group__location_id'))
    locations = Location.objects.filter(id__in={i for i in located.values() if i}).select_related(
        'parent__parent__parent')
    chains = {}
    for location in locations:
        chain, node = [], location
        while node is not None and len(chain) < 10:
            chain.append(node)
            node = node.parent
        district = next((n for n in chain if n.type == 'D'), chain[-1])
        chains[location.id] = chain[chain.index(district):]
    return {account_id: chains.get(location_id) for account_id, location_id in located.items()}


def on_accounts_withdrawn(sender=None, accounts=None, user=None, **kwargs):
    from collections import Counter

    if not accounts:
        return
    by_district, chains = {}, _district_chains(accounts)
    for account in accounts:
        chain = chains.get(account.id)
        by_district.setdefault(chain[0].id if chain else None, (chain, []))[1].append(account)
    for district_id, (chain, members) in by_district.items():
        marker = (members[0].json_ext or {}).get('verification_withdrawn') or {}
        reasons = Counter(((a.json_ext or {}).get('verification_withdrawn') or {}).get('code') for a in members)
        where = f' in {chain[0].name}' if chain else ''
        NotificationService().notify(
            'case.account.withdrawn',
            subject=f'{len(members)} payment account(s){where} were not sent to GePG',
            body='; '.join(f'{n} {WITHDRAWN_TEXT.get(code, code or "other")}' for code, n in reasons.most_common())
                 + '. Correct them in Case Management ▸ Accounts to correct.',
            target_route=WITHDRAWN_ROUTE,
            group_key=f'gepg.withdrawn:{marker.get("at", "")}:{district_id or "-"}',
            actor=user,
            location_ids=[n.id for n in chain] if chain else [],
        )


GEPG_REQUESTS_ROUTE = '/tasafPayment/verificationResults?verification=requests&channel=gepg'
TIPS_REQUESTS_ROUTE = '/tasafPayment/verificationResults?verification=requests&channel=tips'
DECISION_TEXT = (('VERIFIED', 'verified'), ('FAILED', 'failed'), ('MANUAL', 'need review'))


def on_gepg_answered(sender=None, request=None, counts=None, **kwargs):
    if request is None:
        return
    counts = counts or {}
    parts = [f'{counts.get(code, 0)} {text}' for code, text in DECISION_TEXT]
    if counts.get('UNCHECKED'):
        parts.append(f"{counts['UNCHECKED']} not checked (provider did not answer)")
    waiting = counts.get('PENDING', 0)
    NotificationService().notify(
        'payment.gepg.answered',
        subject=f'GePG answered {request.acc_verif_id} ({request.fsp_code}): ' + ', '.join(parts),
        body=f'{waiting} account(s) still waiting for an answer.' if waiting else '',
        target_route=GEPG_REQUESTS_ROUTE,
        source_ref=request.acc_verif_id,
        group_key=f'gepg.answered:{request.acc_verif_id}:{sum(counts.values()) - waiting}',
    )


def on_gepg_unanswered(sender=None, request=None, minutes=None, **kwargs):
    if request is None:
        return
    NotificationService().notify(
        'payment.gepg.unanswered',
        subject=f'GePG has not answered {request.acc_verif_id} ({request.fsp_code}) after {minutes} minutes',
        body=f'{request.item_count} account(s) are waiting. Give GePG the request ID '
             f'{request.esb_request_id or request.acc_verif_id} to trace it.',
        target_route=GEPG_REQUESTS_ROUTE,
        source_ref=request.acc_verif_id,
        group_key=f'gepg.unanswered:{request.acc_verif_id}',
    )


def on_tips_answered(sender=None, request=None, counts=None, **kwargs):
    if request is None:
        return
    counts = counts or {}
    parts = [f'{counts.get(code, 0)} {text}' for code, text in DECISION_TEXT]
    if counts.get('UNCHECKED'):
        parts.append(f"{counts['UNCHECKED']} not checked (no answer for the account)")
    waiting = counts.get('PENDING', 0)
    NotificationService().notify(
        'payment.tips.answered',
        subject=f'TIPS answered {request.msg_id} ({request.fsp_code}): ' + ', '.join(parts),
        body=f'{waiting} account(s) still waiting for an answer.' if waiting else '',
        target_route=TIPS_REQUESTS_ROUTE,
        source_ref=request.msg_id,
        group_key=f'tips.answered:{request.msg_id}:{sum(counts.values()) - waiting}',
    )


def on_tips_unanswered(sender=None, request=None, hours=None, **kwargs):
    if request is None:
        return
    NotificationService().notify(
        'payment.tips.unanswered',
        subject=f'TIPS did not answer {request.msg_id} ({request.fsp_code}) within {hours} hours',
        body=f'{request.item_count} account(s) went back to be sent again. Give MoF the GovESB request ID '
             f'{request.esb_request_id or request.msg_id} to trace it.',
        target_route=TIPS_REQUESTS_ROUTE,
        source_ref=request.msg_id,
        group_key=f'tips.unanswered:{request.msg_id}',
    )


def on_verification_send_failed(sender=None, channel=None, request=None, reason=None, **kwargs):
    if request is None:
        return
    tips = channel == 'TIPS'
    ref = request.msg_id if tips else request.acc_verif_id
    NotificationService().notify(
        'payment.verification.send_failed',
        subject=f"{'TIPS' if tips else 'GePG'} request {ref} ({request.fsp_code}) was not sent",
        body=f'{request.item_count} account(s) went back to be sent again. Reason: {reason or "-"}',
        target_route=TIPS_REQUESTS_ROUTE if tips else GEPG_REQUESTS_ROUTE,
        source_ref=ref,
        group_key=f'verification.send_failed:{ref}',
    )


WITHDRAWAL_DONE = ('Final: the unapplied record is closed at MUSE. The household is paid on a normal paylist '
                   'once its account is verified again.')


def on_withdrawal_event(sender=None, event=None, user=None, **kw):
    service = NotificationService()
    common = {'target_route': UNAPPLIED_ROUTE, 'actor': user}
    if event == 'sent':
        run = kw.get('run') or ''
        received, rejected, waiting, failed, skipped = (
            int(kw.get(k) or 0) for k in ('received', 'rejected', 'waiting', 'failed', 'skipped'))
        if received:
            service.notify('payment.muse.withdrawal_received',
                           subject=f'MUSE accepted {received} unapplied withdrawal(s)', body=WITHDRAWAL_DONE,
                           source_ref=run, group_key=f'withdraw:{run}:RECEIVED', **common)
        problems = []
        if rejected:
            problems.append(f'{rejected} refused by MUSE' + (f': {kw.get("reason")}' if kw.get('reason') else ''))
        if failed:
            problems.append(f'{failed} not sent' + (f' ({kw.get("error")})' if kw.get('error') else ''))
        if skipped:
            problems.append(f'{skipped} without a payment reference')
        if waiting:
            problems.append(f'{waiting} sent, waiting for MUSE')
        if rejected or failed or skipped:
            service.notify('payment.muse.withdrawal_problem',
                           subject=f'{rejected + failed + skipped} unapplied withdrawal(s) did not go through',
                           body='; '.join(problems) + '. They are back in the withdraw tab.',
                           source_ref=run, group_key=f'withdraw:{run}:PROBLEM', **common)
    elif event == 'answered':
        msg_id, references = kw.get('msg_id') or '', ', '.join(r for r in kw.get('references') or [] if r)
        if kw.get('status') == 'REJECTED':
            service.notify('payment.muse.withdrawal_problem',
                           subject=f'MUSE refused the withdrawal of {references or msg_id}',
                           body=f"{kw.get('reason') or 'No reason given'}. It is back in the withdraw tab.",
                           source_ref=msg_id, group_key=f'withdraw:{msg_id}:REJECTED', **common)
        else:
            service.notify('payment.muse.withdrawal_received',
                           subject=f'MUSE accepted the withdrawal of {references or msg_id}', body=WITHDRAWAL_DONE,
                           source_ref=msg_id, group_key=f'withdraw:{msg_id}:RECEIVED', **common)
    elif event == 'unanswered':
        count, ids = int(kw.get('count') or 0), [i for i in kw.get('msg_ids') or [] if i]
        service.notify('payment.muse.withdrawal_problem',
                       subject=f'MUSE has not answered {count} unapplied withdrawal(s) '
                               f'after {int(kw.get("minutes") or 0)} minutes',
                       body='Give MUSE the message IDs to trace them: ' + ', '.join(ids[:10])
                            + (f' and {len(ids) - 10} more' if len(ids) > 10 else ''),
                       source_ref=kw.get('run') or '', group_key=f'withdraw:unanswered:{kw.get("run") or ""}',
                       **common)


ACCOUNT_CHECK_ROUTE = '/tasafPayment/workspace?tab=verification&verification=check'


def on_account_check_done(sender=None, job=None, **kwargs):
    if job is None or not job.created_by_user_id:
        return
    from core.models import User
    uploader = User.objects.filter(id=job.created_by_user_id).first()
    if uploader is None:
        return
    from tasaf_payment.models import AccountCheckResult, AccountCheckStatus
    if job.status == AccountCheckStatus.CANCELLED:
        subject = f'Bulk account check failed: {job.file_name or job.uuid} could not be prepared'
        body = ('Nothing was sent. Start it again; if it fails again, ask the system administrator to check '
                'the worker log.')
    else:
        verified = job.rows.filter(result=AccountCheckResult.VERIFIED).count()
        subject = f'Bulk account check ready: {job.file_name or job.uuid} ({verified} of {job.valid_count} verified)'
        body = 'Open Bulk check to download the results.'
    NotificationService().notify(
        'payment.account_check.done',
        subject=subject,
        body=body,
        target_route=ACCOUNT_CHECK_ROUTE,
        source_ref=str(job.uuid),
        group_key=f'account_check.done:{job.uuid}',
        subject_user=uploader,
    )


def on_unapplied_bulk_done(sender=None, user=None, result=None, **kwargs):
    if user is None or not result:
        return
    decided = sum((result.get('decided') or {}).values())
    refused = sum(r['count'] for r in result.get('refused') or [])
    NotificationService().notify(
        'payment.unapplied.bulk_done',
        subject=f'Unapplied payments decided: {decided} of {result.get("total", decided + refused)}'
                + (f', {refused} refused' if refused else ''),
        body='; '.join(f'{r["count"]}: {r["reason"]}' for r in (result.get('refused') or [])[:3])
             or 'Every selected payment was decided.',
        target_route=UNAPPLIED_ROUTE,
        source_ref=result.get('batch'),
        group_key=f'unapplied.bulk:{result.get("batch")}',
        subject_user=user,
    )
