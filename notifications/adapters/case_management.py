import logging

from notifications.services import notify_on_commit

logger = logging.getLogger(__name__)

HOUSEHOLD_ROUTE = '/groups/group/{id}'
FOLLOW_UP_ROUTE = '/caseManagement/followUps/{id}'
PENDING_UPDATES_ROUTE = '/caseManagement/pendingUpdates'

DATA_UPDATE_LABELS = {
    'IndividualService.update': 'Member update',
    'GroupIndividualService.update': 'Member update',
    'GroupService.update': 'Household update',
}
_REPRESENTATIVE_FIELDS = ('role', 'recipient_type')

MOBILE_ACTION_LABELS = {
    'update_phone': 'Payment phone change',
    'add_account': 'New payment account',
    'update_representative': 'Representative change',
    'add_member': 'New member',
    'reactivate_household': 'Household reactivation',
    'reactivate_member': 'Member reactivation',
    'school_disability': 'School and disability change',
}


def _pending_label(pending):
    action = (pending.summary or {}).get('action')
    return MOBILE_ACTION_LABELS.get(action) or pending.get_update_type_display()


SCHOOL_DISABILITY_WORDS = {
    'SCHOOL_NOT_IN_SCHOOL': 'Not in school', 'SCHOOL_PRIMARY': 'Primary', 'SCHOOL_SECONDARY': 'Secondary',
    'DISABILITY_NONE': 'No disability', 'DISABILITY_VISUAL': 'Seeing', 'DISABILITY_HEARING': 'Hearing',
    'DISABILITY_MOBILITY': 'Walking', 'DISABILITY_MEMORY': 'Remembering', 'DISABILITY_SELFCARE': 'Self-care',
    'DISABILITY_MUTE': 'Communicating', 'DISABILITY_ALBINISM': 'Albinism', None: 'Not answered',
}


def _school_disability_lines(pending):
    def words(value):
        values = value if isinstance(value, list) else [value]
        return ', '.join(SCHOOL_DISABILITY_WORDS.get(v, str(v)) for v in values)

    lines = []
    for name, change in ((pending.summary or {}).get('changes') or {}).items():
        if change.get('before') != change.get('after'):
            field, _, person = name.partition('|')
            lines.append(f"{person}, {field}: {words(change.get('before'))} -> {words(change.get('after'))}")
    return '\n'.join(lines)


def _notify_school_disability_changed(pending, actor):
    notify_on_commit(
        type_code='case.update.school_disability_changed',
        subject=f'School and disability changed — household {pending.group.code}',
        body=_school_disability_lines(pending),
        target_route=HOUSEHOLD_ROUTE.format(id=pending.group_id),
        source_ref=str(pending.id),
        actor=actor,
    )


def _payload(kwargs):
    data = kwargs.get('data') or []
    args = data[0] if len(data) > 0 else ()
    kwds = data[1] if len(data) > 1 else {}
    return args, (kwds or {}), kwargs.get('result')


def _actor(kwargs):
    return getattr(kwargs.get('cls_'), 'user', None)


def _succeeded(result):
    return isinstance(result, dict) and result.get('success')


def _data(result):
    return (result or {}).get('data') or {}


def _location_ids(group):
    ids, location = [], getattr(group, 'location', None) if group is not None else None
    while location is not None and len(ids) < 10:
        ids.append(location.id)
        location = location.parent
    return ids


def on_payment_change(**kwargs):
    from case_management.apps import CaseManagementConfig
    from case_management.models import PaymentChangeAudit

    try:
        if CaseManagementConfig.enable_payment_change_approval:
            return
        _, _, result = _payload(kwargs)
        data = _data(result)
        if not _succeeded(result) or data.get('queued') or not data.get('is_material'):
            return
        audit = PaymentChangeAudit.objects.filter(id=_data(result).get('id')).first()
        if not audit:
            return
        group = getattr(audit.group_beneficiary, 'group', None)
        notify_on_commit(
            type_code='case.payment_change.submitted',
            subject='Payment change awaiting approval',
            body=f"{audit.get_change_type_display()} on household "
                 f"{getattr(group, 'code', 'unknown')} — reason {audit.reason_code or 'not given'}",
            target_route=HOUSEHOLD_ROUTE.format(id=getattr(group, 'id', '')),
            source_ref=str(audit.id),
            group_key=f'case.payment_change:{audit.payment_account_id}',
            actor=_actor(kwargs),
            location_ids=_location_ids(group),
        )
    except Exception:
        logger.exception('notifications: case payment change adapter failed')


def on_case_task_created(**kwargs):
    """A case request was parked for a checker."""
    from case_management.services import (
        DEACTIVATE_HOUSEHOLD_EVENT, DEACTIVATE_MEMBER_EVENT, PAYMENT_CHANGE_EVENT,
    )

    LABELS = {
        PAYMENT_CHANGE_EVENT: 'Payment change',
        DEACTIVATE_MEMBER_EVENT: 'Member deactivation',
        DEACTIVATE_HOUSEHOLD_EVENT: 'Household deactivation',
    }
    try:
        _, _, result = _payload(kwargs)
        if not _succeeded(result):
            return
        task = _data(result)
        event = (task.get('business_event') or '')
        if event in DATA_UPDATE_LABELS:
            _notify_data_update_queued(task, kwargs)
            return
        if event not in LABELS:
            return

        data = task.get('data') or {}
        group = _group_for_task(event, data)
        notify_on_commit(
            type_code='case.update.queued',
            subject=f'{LABELS[event]} waiting for approval',
            body=(f"Reason {data.get('reason_code') or 'not given'}"
                  + (f" — household {group.code}" if group is not None else '')),
            target_route='/tasksManagement/tasks',
            source_ref=str(task.get('id') or ''),
            group_key=f"case.task:{task.get('id')}",
            actor=_actor(kwargs),
            location_ids=_location_ids(group),
        )
    except Exception:
        logger.exception('notifications: case task adapter failed')


def _load_task(task_id):
    from tasks_management.models import Task
    return Task.objects.filter(id=task_id).select_related('entity_type', 'user_created').first()


def _household_of_task(task):
    from case_management.services import _task_target, household_of
    target = _task_target(task)
    return household_of(target) if target is not None else None


def _is_representative_change(data):
    current, incoming = data.get('current_data') or {}, data.get('incoming_data') or {}
    return any(f in incoming and incoming.get(f) != current.get(f) for f in _REPRESENTATIVE_FIELDS)


def _data_update_label(event, data):
    return 'Representative change' if _is_representative_change(data) else DATA_UPDATE_LABELS[event]


def _notify_data_update_queued(task_repr, kwargs):
    task = _load_task(task_repr.get('id'))
    if task is None:
        return
    data = task.data or {}
    group = _household_of_task(task)
    notify_on_commit(
        type_code='case.update.queued',
        subject=f'{_data_update_label(task.business_event, data)} waiting for approval',
        body=f"Household {group.code}" if group is not None else '',
        target_route=PENDING_UPDATES_ROUTE,
        source_ref=str(task.id),
        group_key=f'case.task:{task.id}',
        actor=_actor(kwargs),
        location_ids=_location_ids(group),
    )


def on_data_update_task_complete(**kwargs):
    from case_management.models import PendingDataUpdate

    try:
        _, _, result = _payload(kwargs)
        if not _succeeded(result):
            return
        task_repr = _data(result).get('task') or {}
        task = _load_task(task_repr.get('id'))
        if task is None:
            return
        pending = PendingDataUpdate.objects.filter(task_id=task.id, is_deleted=False).first()
        if task.business_event in DATA_UPDATE_LABELS:
            label = _data_update_label(task.business_event, task.data or {})
            group = _household_of_task(task)
        elif pending is not None:
            label, group = pending.get_update_type_display(), pending.group
        else:
            return
        submitter = (pending.submitted_by if pending and pending.submitted_by_id else task.user_created)
        if submitter is None:
            return
        approved = task.status == task.Status.COMPLETED
        note = ((pending.summary or {}).get('decision_note') if pending else None) or ''
        notify_on_commit(
            type_code='case.update.decided',
            subject=f"Your {label.lower()} was "
                    f"{'approved' if approved else 'rejected'}"
                    + (f" — household {group.code}" if group is not None else ''),
            body=note,
            target_route=PENDING_UPDATES_ROUTE,
            source_ref=str(task.id),
            group_key=f'case.task.decided:{task.id}',
            actor=_actor(kwargs),
            subject_user=submitter,
        )
    except Exception:
        logger.exception('notifications: case data-update decision adapter failed')


def _group_for_task(event, data):
    """Resolve the household a queued request concerns, for the location-scoped audience."""
    from case_management.services import DEACTIVATE_MEMBER_EVENT, PAYMENT_CHANGE_EVENT
    from individual.models import Group, GroupIndividual
    from tasaf_payment.models import PaymentAccount

    try:
        if event == PAYMENT_CHANGE_EVENT:
            account = PaymentAccount.objects.filter(
                id=data.get('payment_account_id')).select_related(
                'group_beneficiary__group').first()
            return getattr(account.group_beneficiary, 'group', None) if account else None
        if event == DEACTIVATE_MEMBER_EVENT:
            membership = GroupIndividual.objects.filter(
                id=data.get('group_individual_id')).select_related('group').first()
            return membership.group if membership else None
        return Group.objects.filter(id=data.get('group_id')).first()
    except Exception:
        return None


def on_pending_decided(**kwargs):
    from case_management.models import PendingDataUpdate
    from case_management.services import E_PAYMENT_OFFICER, HQ_NAMES, hq_approver

    try:
        _, _, result = _payload(kwargs)
        if not _succeeded(result):
            return
        pending = PendingDataUpdate.objects.filter(id=_data(result).get('id')).select_related('group').first()
        if not pending:
            return
        if pending.status == 'PENDING' and pending.review_stage == 'TMU':
            approver = hq_approver(pending.update_type)
            payment = approver == E_PAYMENT_OFFICER
            notify_on_commit(
                type_code='case.payment_change.hq_review' if payment else 'case.update.tmu_review',
                subject=f"{_pending_label(pending)} approved by the TMO, waiting for the {HQ_NAMES[approver]}"
                        + (f" — household {pending.group.code}" if pending.group_id else ''),
                body=(pending.summary or {}).get('tmo_decision', {}).get('note') or '',
                target_route=PENDING_UPDATES_ROUTE,
                source_ref=str(pending.id),
                group_key=f'case.pending:{pending.id}',
                actor=_actor(kwargs),
            )
            return
        if pending.is_proposal and pending.task_id:
            return
        if (pending.summary or {}).get('action') == 'school_disability' and _data(result).get('applied'):
            _notify_school_disability_changed(pending, _actor(kwargs))
        notify_on_commit(
            type_code='case.update.decided' if pending.is_proposal else 'case.payment_change.decided',
            subject=f"Your {_pending_label(pending).lower()} was "
                    f"{pending.get_status_display().lower()}"
                    + (f" — household {pending.group.code}" if pending.group_id else ''),
            body=(pending.summary or {}).get('decision_note') or '',
            target_route=HOUSEHOLD_ROUTE.format(id=pending.group_id or ''),
            source_ref=str(pending.id),
            actor=_actor(kwargs),
            subject_user=pending.submitted_by,
        )
    except Exception:
        logger.exception('notifications: case pending decision adapter failed')


def on_pending_note(**kwargs):
    from case_management.models import PendingDataUpdate

    try:
        args, kwds, result = _payload(kwargs)
        if not _succeeded(result):
            return
        pending = PendingDataUpdate.objects.filter(id=_data(result).get('pending_id')).select_related('group').first()
        if not pending:
            return
        note = kwds.get('note') or (args[1] if len(args) > 1 else '')
        notify_on_commit(
            type_code='case.update.note',
            subject=f"Note on {_pending_label(pending).lower()}"
                    + (f" — household {pending.group.code}" if pending.group_id else ''),
            body=(note or '')[:280],
            target_route=PENDING_UPDATES_ROUTE,
            source_ref=str(_data(result).get('id')),
            actor=_actor(kwargs),
            location_ids=_location_ids(pending.group) or ([pending.location_id] if pending.location_id else []),
        )
        if pending.status == 'PENDING' and pending.review_stage == 'TMU':
            _note_to_hq(pending, note, _actor(kwargs))
    except Exception:
        logger.exception('notifications: case pending note adapter failed')


def _note_to_hq(pending, note, actor):
    """A note on an update already waiting at HQ goes to whoever gives that HQ approval."""
    from case_management.services import HQ_NAMES, hq_approver, hq_decide_perms
    from notifications.audience import _users_with_right

    recipients = [u for right in hq_decide_perms(pending.update_type) for u in _users_with_right(right)
                  if u.id != getattr(actor, 'id', None)]
    if not recipients:
        return
    notify_on_commit(
        type_code='case.update.hq_note',
        subject=f"TMO note on {_pending_label(pending).lower()}, waiting for the "
                f"{HQ_NAMES[hq_approver(pending.update_type)]}"
                + (f" — household {pending.group.code}" if pending.group_id else ''),
        body=(note or '')[:280],
        target_route=PENDING_UPDATES_ROUTE,
        source_ref=str(pending.id),
        actor=actor,
        recipients=recipients,
    )


def on_mobile_proposal(**kwargs):
    from case_management.models import PendingDataUpdate

    try:
        _, _, result = _payload(kwargs)
        if not _succeeded(result):
            return
        pending = PendingDataUpdate.objects.filter(id=_data(result).get('pending_id')).select_related('group').first()
        if not pending:
            return
        group = pending.group
        notify_on_commit(
            type_code='case.update.queued',
            subject=f"{_pending_label(pending)}{' from the field app' if pending.channel == 'MOBILE' else ''}"
                    ' waiting for approval',
            body=f"Household {group.code}" if group is not None else '',
            target_route=PENDING_UPDATES_ROUTE,
            source_ref=str(pending.id),
            group_key=f'case.pending:{pending.id}',
            actor=_actor(kwargs),
            location_ids=_location_ids(group),
        )
    except Exception:
        logger.exception('notifications: case mobile proposal adapter failed')


def on_household_deactivated(**kwargs):
    from case_management.models import HouseholdDeactivation

    try:
        _, _, result = _payload(kwargs)
        if not _succeeded(result):
            return
        record = HouseholdDeactivation.objects.filter(id=_data(result).get('id')).first()
        if not record:
            return
        notify_on_commit(
            type_code='case.household.deactivated',
            subject=f'Household {record.group.code} deactivated',
            body=f"{record.get_mode_display()} — {record.reason_code}"
                 f" effective {record.effective_date}",
            target_route=HOUSEHOLD_ROUTE.format(id=record.group_id),
            source_ref=str(record.id),
            actor=_actor(kwargs),
            location_ids=_location_ids(record.group),
        )
    except Exception:
        logger.exception('notifications: case deactivation adapter failed')


def on_follow_up_added(**kwargs):
    from case_management.models import FollowUpRemark

    try:
        _, _, result = _payload(kwargs)
        if not _succeeded(result):
            return
        remark = FollowUpRemark.objects.filter(id=_data(result).get('id')).first()
        if not remark or not remark.assigned_to_id:
            return
        notify_on_commit(
            type_code='case.followup.assigned',
            subject=f'Follow-up assigned: {remark.get_category_display()}',
            body=remark.remark[:280],
            target_route=FOLLOW_UP_ROUTE.format(id=remark.id),
            source_ref=str(remark.id),
            actor=_actor(kwargs),
            subject_user=remark.assigned_to,
        )
    except Exception:
        logger.exception('notifications: case follow-up adapter failed')


def on_follow_up_status(**kwargs):
    from case_management.models import FollowUpRemark, FollowUpStatus

    try:
        _, _, result = _payload(kwargs)
        if not _succeeded(result):
            return
        if _data(result).get('status') != FollowUpStatus.ESCALATED:
            return
        remark = FollowUpRemark.objects.filter(id=_data(result).get('id')).first()
        if not remark:
            return
        notify_on_commit(
            type_code='case.followup.escalated',
            subject=f'Follow-up escalated: {remark.get_category_display()}',
            body=remark.remark[:280],
            target_route=FOLLOW_UP_ROUTE.format(id=remark.id),
            source_ref=str(remark.id),
            actor=_actor(kwargs),
            location_ids=_location_ids(remark.group),
        )
    except Exception:
        logger.exception('notifications: case escalation adapter failed')
