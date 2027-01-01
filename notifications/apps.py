"""AppConfig for the Notifications module (module 28, rights 28xxxx)."""
import logging
import uuid

from django.apps import AppConfig
from django.db.models.signals import post_migrate

logger = logging.getLogger(__name__)

MODULE_NAME = 'notifications'
IMIS_ADMINISTRATOR_SYSTEM = 64

DEFAULT_CONFIG = {
    # Rights
    'gql_notification_search_perms': ['280001'],
    'gql_notification_mark_read_perms': ['280002'],
    'gql_preference_manage_perms': ['280003'],
    'gql_notification_admin_perms': ['280901'],
    # Behaviour
    'channels_enabled': ['INAPP'],
    'bell_poll_seconds': 60,
    'bell_dropdown_size': 10,
    'retention_days': 90,
    'fanout_max_recipients': 500,
    'seed_types': True,
    # approval flow domain -> FE route for the DOMAIN record. {id} is the domain object id.
    'domain_routes': {
        'access_request.AccessRequest': '/access-requests/request/{id}',
        'tasaf_payment.Paylist': '/tasafPayment/paylist/{id}',
        'training.Training': '/trainings/training/{id}',
        'social_protection.Beneficiary': '/groups/group/{id}',
        'communications.CommunicationActivity': '/communications/activities/activity/{id}',
        'tasaf_payment.MuseChangeRequest': '/tasafPayment/workspace?tab=muse&integration={integration}',
    },
    'approver_routes': {
        'training.Training': '/approval/request/{request_id}',
        'tasaf_payment.MuseChangeRequest': '/approval/request/{request_id}',
    },
    # used when the domain has no mapping, or the domain record id is unknown
    'fallback_approval_route': '/approval/request/{request_id}',
}

PERSONAL_RIGHTS = (280001, 280002, 280003)
ALL_RIGHTS = [280001, 280002, 280003, 280901]

# Seeded idempotently by code; existing rows are never overwritten.
# api_etl gql_mutation_execute_api_etl_rule_perms — the right that starts an import.
IMPORT_RIGHT = '953002'
IMPORT_AUDIENCE = {'kind': 'right', 'right': IMPORT_RIGHT, 'exclude_actor': False}

ICT_AUDIENCE = {'kind': 'right', 'right': '230202', 'exclude_actor': False}
APPROVER_AUDIENCE = {
    'kind': 'union',
    'of': [{'kind': 'right', 'right': '230201'}, {'kind': 'right', 'right': '230202'}],
}

# case_management: approvers hold 290502, officers 290203; both narrowed to the event's districts.
CASE_APPROVER_AUDIENCE = {'kind': 'right', 'right': '290502',
                          'location_scope': 'request', 'exclude_actor': True}
CASE_TMU_AUDIENCE = {'kind': 'right', 'right': '290503', 'exclude_actor': True}
CASE_EPO_HQ_AUDIENCE = {'kind': 'right', 'right': '290505', 'exclude_actor': True}
CASE_FIELD_STAFF_AUDIENCE = {'kind': 'union', 'of': [
    {'kind': 'role', 'role': 'PSSN Coordinator', 'location_scope': 'request', 'exclude_actor': True},
    {'kind': 'role', 'role': 'PAA Facilitator', 'location_scope': 'request', 'exclude_actor': True},
]}
CASE_OFFICER_AUDIENCE = {'kind': 'right', 'right': '290203',
                         'location_scope': 'request', 'exclude_actor': True}

# case_management gql_account_correction_search_perms: who works Accounts to correct.
ACCOUNT_CORRECTION_AUDIENCE = {'kind': 'right', 'right': '290205',
                               'location_scope': 'request', 'exclude_actor': False}

# tasaf_payment gql_run_verification_perms: who sends accounts to GePG hears its answers.
VERIFICATION_AUDIENCE = {'kind': 'right', 'right': '270101', 'exclude_actor': False}

# tasaf_payment: whoever can approve (270303) or submit (270304) a paylist follows MUSE's answers.
PAYMENT_AUDIENCE = {
    'kind': 'union',
    'of': [{'kind': 'right', 'right': '270303', 'exclude_actor': False},
           {'kind': 'right', 'right': '270304', 'exclude_actor': False}],
}

UNAPPLIED_AUDIENCE = {'kind': 'right', 'right': '270402', 'exclude_actor': False}
UNAPPLIED_MANAGER_AUDIENCE = {'kind': 'right', 'right': '270403', 'exclude_actor': False}

WITHDRAWAL_AUDIENCE = {
    'kind': 'union',
    'of': [UNAPPLIED_AUDIENCE, UNAPPLIED_MANAGER_AUDIENCE, {'kind': 'actor'}],
}

DEFAULT_TYPES = [
    {
        'code': 'payment.muse.batch_status',
        'label': 'MUSE moved a paylist on (received, accepted, sent to bank)',
        'category': 'SYSTEM', 'severity': 'INFO',
        'audience_rule': PAYMENT_AUDIENCE,
    },
    {
        'code': 'payment.gepg.answered',
        'label': 'GePG answered an account verification request',
        'category': 'SYSTEM', 'severity': 'INFO',
        'audience_rule': VERIFICATION_AUDIENCE,
    },
    {
        'code': 'payment.account_check.done',
        'label': 'A bulk account check has its results',
        'category': 'SYSTEM', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'payment.unapplied.bulk_done',
        'label': 'A bulk decision on unapplied payments has finished',
        'category': 'SYSTEM', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'payment.gepg.unanswered',
        'label': 'GePG has not answered an account verification request',
        'category': 'SYSTEM', 'severity': 'WARNING',
        'audience_rule': VERIFICATION_AUDIENCE,
    },
    {
        'code': 'payment.tips.answered',
        'label': 'TIPS answered an account verification lookup',
        'category': 'SYSTEM', 'severity': 'INFO',
        'audience_rule': VERIFICATION_AUDIENCE,
    },
    {
        'code': 'payment.tips.unanswered',
        'label': 'TIPS did not answer an account verification lookup',
        'category': 'SYSTEM', 'severity': 'WARNING',
        'audience_rule': VERIFICATION_AUDIENCE,
    },
    {
        'code': 'payment.verification.send_failed',
        'label': 'An account verification request to TIPS or GePG was not sent',
        'category': 'SYSTEM', 'severity': 'WARNING',
        'audience_rule': VERIFICATION_AUDIENCE,
    },
    {
        'code': 'payment.muse.batch_rejected',
        'label': 'MUSE rejected a paylist',
        'category': 'SYSTEM', 'severity': 'WARNING',
        'audience_rule': PAYMENT_AUDIENCE,
    },
    {
        'code': 'payment.muse.unapplied',
        'label': 'Payments on a paylist came back unapplied',
        'category': 'SYSTEM', 'severity': 'ACTION',
        'audience_rule': UNAPPLIED_AUDIENCE,
    },
    {
        'code': 'payment.muse.unapplied_overdue',
        'label': 'Unapplied payments are still undecided after the reminder delay',
        'category': 'SYSTEM', 'severity': 'ACTION',
        'audience_rule': UNAPPLIED_MANAGER_AUDIENCE,
    },
    {
        'code': 'payment.muse.withdrawal_received',
        'label': 'MUSE accepted unapplied withdrawals',
        'category': 'SYSTEM', 'severity': 'INFO',
        'audience_rule': WITHDRAWAL_AUDIENCE,
    },
    {
        'code': 'payment.muse.withdrawal_problem',
        'label': 'Unapplied withdrawals were refused, not sent, or not answered by MUSE',
        'category': 'SYSTEM', 'severity': 'WARNING',
        'audience_rule': WITHDRAWAL_AUDIENCE,
    },
    {
        'code': 'payment.disbursement.signed',
        'label': 'A disbursement is signed; the Disbursement Manager releases its batches',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': {'kind': 'right', 'right': '270306', 'exclude_actor': False},
    },
    {
        'code': 'payment.disbursement.approved',
        'label': 'A disbursement is released; its paylists are ready to submit to MUSE',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': {'kind': 'right', 'right': '270304', 'exclude_actor': False},
    },
    {
        'code': 'payment.preaudit.sent',
        'label': 'Pre-audit findings were sent to PCT for correction',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': {'kind': 'right', 'right': '270204', 'exclude_actor': True},
    },
    {
        'code': 'payment.preaudit.corrected',
        'label': 'PCT corrected pre-audit findings; the auditor reviews them',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': {'kind': 'right', 'right': '270203', 'exclude_actor': True},
    },
    {
        'code': 'payment.preaudit.sent_back',
        'label': 'The auditor sent pre-audit findings back to PCT',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': {'kind': 'right', 'right': '270204', 'exclude_actor': True},
    },
    {
        'code': 'payment.preaudit.closed',
        'label': 'The auditor accepted or excluded pre-audit findings PCT answered',
        'category': 'SYSTEM', 'severity': 'INFO',
        'audience_rule': {'kind': 'right', 'right': '270204', 'exclude_actor': True},
    },
    {
        'code': 'payment.muse.closed',
        'label': 'A paylist is closed (every payment settled or unapplied)',
        'category': 'SYSTEM', 'severity': 'INFO',
        'audience_rule': PAYMENT_AUDIENCE,
    },
    {
        'code': 'case.update.queued',
        'label': 'A case update is waiting for approval',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': CASE_APPROVER_AUDIENCE,
    },
    {
        'code': 'case.payment_change.submitted',
        'label': 'A payment change is waiting for approval',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': CASE_APPROVER_AUDIENCE,
    },
    {
        # exclude_actor False: the submitter is exactly who wants to know the outcome.
        'code': 'case.payment_change.decided',
        'label': 'Your payment change was decided',
        'category': 'APPROVAL', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject', 'exclude_actor': False},
    },
    {
        'code': 'case.update.tmu_review',
        'label': 'A household or member update approved by the TMO is waiting for the PCT Officer (HQ)',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': CASE_TMU_AUDIENCE,
    },
    {
        'code': 'case.update.school_disability_changed',
        'label': 'The school or disability answers of a household were changed',
        'category': 'SYSTEM', 'severity': 'INFO',
        'audience_rule': CASE_TMU_AUDIENCE,
    },
    {
        'code': 'case.payment_change.hq_review',
        'label': 'A payment-account change approved by the TMO is waiting for the E-Payment Officer (HQ)',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': CASE_EPO_HQ_AUDIENCE,
    },
    {
        # Recipients are passed in: holders of the HQ right that decides this update.
        'code': 'case.update.hq_note',
        'label': 'A TMO added a note on an update waiting for your HQ approval',
        'category': 'APPROVAL', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'community_session.no_facilitator',
        'label': 'A planned community session has no facilitator',
        'category': 'SYSTEM', 'severity': 'ACTION',
        'audience_rule': {'kind': 'role', 'role': 'PSSN Coordinator',
                          'location_scope': 'request', 'exclude_actor': False},
    },
    {
        'code': 'community_session.submitted',
        'label': 'A community session is waiting for your review',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': {'kind': 'right', 'right': '310301', 'location_scope': 'request'},
    },
    {
        'code': 'community_session.returned',
        'label': 'A community session you submitted was sent back',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'case.update.note',
        'label': 'A TMO added a note on a household or member update',
        'category': 'SYSTEM', 'severity': 'INFO',
        'audience_rule': CASE_FIELD_STAFF_AUDIENCE,
    },
    {
        # The maker hears how their member / household / representative edit ended.
        'code': 'case.update.decided',
        'label': 'Your household or member update was decided',
        'category': 'APPROVAL', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject', 'exclude_actor': False},
    },
    {
        'code': 'case.payment_account.verified',
        'label': 'A changed payment account came back from verification',
        'category': 'SYSTEM', 'severity': 'INFO',
        'audience_rule': CASE_OFFICER_AUDIENCE,
    },
    {
        'code': 'case.account.withdrawn',
        'label': 'Payment accounts were held back from GePG verification',
        'category': 'SYSTEM', 'severity': 'ACTION',
        'audience_rule': ACCOUNT_CORRECTION_AUDIENCE,
    },
    {
        'code': 'case.household.deactivated',
        'label': 'A household was deactivated',
        'category': 'SYSTEM', 'severity': 'WARNING',
        'audience_rule': CASE_OFFICER_AUDIENCE,
    },
    {
        'code': 'case.followup.assigned',
        'label': 'A follow-up was assigned to you',
        'category': 'SYSTEM', 'severity': 'ACTION',
        'audience_rule': {'kind': 'subject', 'exclude_actor': False},
    },
    {
        'code': 'case.followup.escalated',
        'label': 'A follow-up was escalated',
        'category': 'SYSTEM', 'severity': 'ACTION',
        'audience_rule': CASE_APPROVER_AUDIENCE,
    },
    {
        'code': 'case.followup.overdue',
        'label': 'A follow-up is overdue',
        'category': 'SYSTEM', 'severity': 'WARNING',
        'audience_rule': {'kind': 'subject', 'exclude_actor': False},
    },
    {
        'code': 'approval.step.assigned',
        'label': 'An approval step is waiting for you',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': {'kind': 'actor'},
    },
    {
        'code': 'approval.rejected',
        'label': 'Your request was rejected',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'approval.returned',
        'label': 'Your request was returned for correction',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': {'kind': 'subject'},
    },
    {
        # Recipients are passed in: everyone who approved an earlier step of the request.
        'code': 'approval.stopped_after_you',
        'label': 'A request you approved was rejected or returned at a later step',
        'category': 'APPROVAL', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'approval.finalized',
        'label': 'Your request was finalised',
        'category': 'APPROVAL', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'account.provisioned',
        'label': 'Your account has been created',
        'category': 'ACCOUNT', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject'},
        'is_mandatory': True,
    },
    {
        'code': 'account.ready_to_provision',
        'label': 'An access request is awaiting provisioning',
        'category': 'ACCOUNT', 'severity': 'ACTION',
        'audience_rule': ICT_AUDIENCE,
    },
    {
        'code': 'account.request_rejected',
        'label': 'An access request was not approved',
        'category': 'ACCOUNT', 'severity': 'INFO',
        'audience_rule': APPROVER_AUDIENCE,
        'is_mandatory': True,
    },
    {
        'code': 'import.completed',
        'label': 'An import finished',
        'category': 'IMPORT', 'severity': 'INFO',
        'audience_rule': IMPORT_AUDIENCE,
    },
    {
        'code': 'import.partial',
        'label': 'An import finished with skipped rows',
        'category': 'IMPORT', 'severity': 'WARNING',
        'audience_rule': IMPORT_AUDIENCE,
    },
    {
        'code': 'import.failed',
        'label': 'An import failed',
        'category': 'IMPORT', 'severity': 'WARNING',
        'audience_rule': IMPORT_AUDIENCE,
    },
    {
        'code': 'comms.post_published',
        'label': 'A communication post was published',
        'category': 'COMMS', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'comms.activity.submitted',
        'label': 'A communication activity is waiting for your approval',
        'category': 'COMMS', 'severity': 'ACTION',
        'audience_rule': {'kind': 'actor'},
    },
    {
        'code': 'comms.activity.decided',
        'label': 'Your communication activity was approved or rejected',
        'category': 'COMMS', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'pmt.run.completed',
        'label': 'A PMT cutoff adjustment or rerun you started finished',
        'category': 'SYSTEM', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'pmt.run.failed',
        'label': 'A PMT cutoff adjustment or rerun you started failed',
        'category': 'SYSTEM', 'severity': 'WARNING',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'import.upload.completed',
        'label': 'Your registry upload finished',
        'category': 'IMPORT', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'import.upload.partial',
        'label': 'Your registry upload finished with skipped rows',
        'category': 'IMPORT', 'severity': 'WARNING',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'import.upload.failed',
        'label': 'Your registry upload failed',
        'category': 'IMPORT', 'severity': 'WARNING',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'import.upload.waiting',
        'label': 'Your registry upload was sent for approval',
        'category': 'IMPORT', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'import.legacy.completed',
        'label': 'Your PSSN API import finished',
        'category': 'IMPORT', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'import.legacy.partial',
        'label': 'Your PSSN API import finished with errors',
        'category': 'IMPORT', 'severity': 'WARNING',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'import.legacy.failed',
        'label': 'Your PSSN API import failed',
        'category': 'IMPORT', 'severity': 'WARNING',
        'audience_rule': {'kind': 'subject'},
    },
    {
        'code': 'registry.task.submitted',
        'label': 'A registry task (upload, PMT formula, PCT enrolment, duplicates) waits for your group',
        'category': 'APPROVAL', 'severity': 'ACTION',
        'audience_rule': {'kind': 'actor'},
    },
    {
        'code': 'registry.task.decided',
        'label': 'A registry task you submitted was approved or rejected',
        'category': 'APPROVAL', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject'},
    },
    # Grievance escalation (grievance_social_protection escalation.py): the adapter names the recipients,
    # owners of the level and the handler, so these audience rules are only a fallback.
    {
        'code': 'grievance.escalated',
        'label': 'A grievance was escalated to you',
        'category': 'GRIEVANCE', 'severity': 'ACTION',
        'audience_rule': {'kind': 'right', 'right': '127013', 'location_scope': 'request'},
    },
    {
        'code': 'grievance.escalated.handler',
        'label': 'A grievance you handle was escalated',
        'category': 'GRIEVANCE', 'severity': 'WARNING',
        'audience_rule': {'kind': 'subject', 'exclude_actor': False},
    },
    {
        'code': 'grievance.filed',
        'label': 'A new grievance in your area needs a handler',
        'category': 'GRIEVANCE', 'severity': 'ACTION',
        'audience_rule': {'kind': 'right', 'right': '127008', 'location_scope': 'request'},
    },
    {
        'code': 'grievance.filed.sensitive',
        'label': 'A Critical or High priority grievance was filed in your area',
        'category': 'GRIEVANCE', 'severity': 'WARNING',
        'audience_rule': {'kind': 'right', 'right': '127007', 'location_scope': 'request'},
    },
    {
        'code': 'grievance.assigned',
        'label': 'A grievance was assigned to you',
        'category': 'GRIEVANCE', 'severity': 'ACTION',
        'audience_rule': {'kind': 'subject', 'exclude_actor': False},
    },
    {
        'code': 'grievance.unassigned',
        'label': 'A grievance you handled was given to someone else',
        'category': 'GRIEVANCE', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject', 'exclude_actor': False},
    },
    {
        'code': 'grievance.resolved',
        'label': 'A resolved grievance waits for the complainant\'s confirmation',
        'category': 'GRIEVANCE', 'severity': 'ACTION',
        'audience_rule': {'kind': 'right', 'right': '127011', 'location_scope': 'request'},
    },
    {
        'code': 'grievance.sent_back',
        'label': 'A grievance you resolved was sent back',
        'category': 'GRIEVANCE', 'severity': 'ACTION',
        'audience_rule': {'kind': 'subject', 'exclude_actor': False},
    },
    {
        'code': 'grievance.reopened',
        'label': 'A grievance you handled was reopened',
        'category': 'GRIEVANCE', 'severity': 'ACTION',
        'audience_rule': {'kind': 'subject', 'exclude_actor': False},
    },
    {
        'code': 'grievance.commented',
        'label': 'Someone commented on a grievance you handle',
        'category': 'GRIEVANCE', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject', 'exclude_actor': False},
    },
    {
        'code': 'grievance.closed',
        'label': 'A grievance you handled or resolved was closed',
        'category': 'GRIEVANCE', 'severity': 'INFO',
        'audience_rule': {'kind': 'subject', 'exclude_actor': False},
    },
    {
        'code': 'grievance.deadline_near',
        'label': 'A grievance you handle is near its deadline',
        'category': 'GRIEVANCE', 'severity': 'WARNING',
        'audience_rule': {'kind': 'subject', 'exclude_actor': False},
    },
]


class NotificationsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = MODULE_NAME

    gql_notification_search_perms = []
    gql_notification_mark_read_perms = []
    gql_preference_manage_perms = []
    gql_notification_admin_perms = []
    channels_enabled = ['INAPP']
    bell_poll_seconds = 60
    bell_dropdown_size = 10
    retention_days = 90
    fanout_max_recipients = 500
    seed_types = True
    domain_routes = {}
    approver_routes = {}
    fallback_approval_route = '/approval/request/{request_id}'

    def ready(self):
        from core.models import ModuleConfiguration
        cfg = ModuleConfiguration.get_or_default(MODULE_NAME, DEFAULT_CONFIG)
        self.__load_config(cfg)
        post_migrate.connect(on_post_migrate, sender=self)

    @classmethod
    def __load_config(cls, cfg):
        for field in cfg:
            if hasattr(NotificationsConfig, field):
                setattr(NotificationsConfig, field, cfg[field])


def on_post_migrate(sender, **kwargs):
    apps = kwargs.get('apps')
    try:
        _seed_admin_rights(apps)
        _seed_personal_rights(apps)
    except Exception:
        logger.warning('notifications: right seeding skipped', exc_info=True)
    try:
        if NotificationsConfig.seed_types:
            _seed_types(apps)
    except Exception:
        logger.warning('notifications: type seeding skipped', exc_info=True)


def _seed_admin_rights(apps):
    role_model = apps.get_model('core', 'Role')
    role_right_model = apps.get_model('core', 'RoleRight')

    role = role_model.objects.filter(
        is_system=IMIS_ADMINISTRATOR_SYSTEM, validity_to__isnull=True
    ).first()
    if not role:
        return
    for right_id in ALL_RIGHTS:
        role_right_model.objects.get_or_create(
            role=role, right_id=right_id, validity_to=None,
            defaults={'audit_user_id': 1},
        )


def _seed_personal_rights(apps):
    """Every role sees its own notifications (the bell); migration 0004 only reached roles that existed then."""
    role_model = apps.get_model('core', 'Role')
    role_right_model = apps.get_model('core', 'RoleRight')
    for role in role_model.objects.filter(validity_to__isnull=True):
        for right_id in PERSONAL_RIGHTS:
            role_right_model.objects.get_or_create(
                role=role, right_id=right_id, validity_to=None, defaults={'audit_user_id': 1})


def _seed_types(apps):
    model = apps.get_model('notifications', 'NotificationType')
    for spec in DEFAULT_TYPES:
        if model.objects.filter(code=spec['code']).exists():
            continue
        model.objects.create(
            id=uuid.uuid4(),
            code=spec['code'],
            label=spec['label'],
            category=spec.get('category', 'SYSTEM'),
            severity=spec.get('severity', 'INFO'),
            default_channels=spec.get('default_channels', ['INAPP']),
            audience_rule=spec.get('audience_rule', {}),
            is_mandatory=spec.get('is_mandatory', False),
            is_active=True,
        )
