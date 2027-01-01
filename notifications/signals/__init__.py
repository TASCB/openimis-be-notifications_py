import logging

logger = logging.getLogger(__name__)


def bind_service_signals():
    from core.service_signals import ServiceSignalBindType
    from core.signals import bind_service_signal
    from notifications.adapters import (
        access_request, api_etl, approval, case_management, communications, community_session, grievance, registry)

    bindings = (
        ('api_etl_service.import_finished', api_etl.on_import_finished_signal),
        ('approval_service.request_approval', approval.on_requested),
        ('approval_service.approve', approval.on_approved),
        ('approval_service.reject', approval.on_rejected),
        ('approval_service.return_for_correction', approval.on_returned),
        ('approval_service.finalized', approval.on_finalized),
        ('approval_service.finalized', access_request.on_approval_finalized),
        ('access_request_service.provision', access_request.on_provisioned),
        ('communications_post_service.publish', communications.on_post_published),
        ('communications_activity_service.transition', communications.on_activity_transition),
        ('task_service.create', case_management.on_case_task_created),
        ('task_service.complete_task', case_management.on_data_update_task_complete),
        ('case_payment_service.update_details', case_management.on_payment_change),
        ('case_pending_service.decide', case_management.on_pending_decided),
        ('case_pending_service.add_note', case_management.on_pending_note),
        ('case_mobile_proposal_service.propose', case_management.on_mobile_proposal),
        ('case_household_service.deactivate_household', case_management.on_household_deactivated),
        ('case_followup_service.add', case_management.on_follow_up_added),
        ('case_followup_service.update_status', case_management.on_follow_up_status),
        ('community_session_service.create', community_session.on_session_saved),
        ('community_session_service.update', community_session.on_session_saved),
        ('community_session_service.submit', community_session.on_submitted),
        ('community_session_service.accept', community_session.on_reviewed),
        ('community_session_service.send_back', community_session.on_reviewed),
        ('individual_service.pmt_run_finished', registry.on_pmt_run_finished),
        ('individual_service.upload_finished', registry.on_upload_finished),
        ('legacy_individual_service.api_import_finished', registry.on_legacy_api_import_finished),
        ('task_service.create', registry.on_task_created),
        ('task_service.complete_task', registry.on_task_completed),
        ('ticket_service.escalate_ticket', grievance.on_escalated),
        ('ticket_service.warn_deadline', grievance.on_deadline_warned),
        ('ticket_service.create', grievance.on_filed),
        ('ticket_service.update', grievance.on_updated),
        ('ticket_service.resolve_ticket', grievance.on_resolved),
        ('ticket_service.send_back_ticket', grievance.on_sent_back),
        ('ticket_service.reopen_ticket', grievance.on_reopened),
        ('ticket_service.close_ticket', grievance.on_closed),
        ('comment_service.create', grievance.on_commented),
    )
    for name, handler in bindings:
        try:
            bind_service_signal(name, handler, bind_type=ServiceSignalBindType.AFTER)
        except Exception:
            logger.warning('notifications: could not bind %s', name, exc_info=True)

    try:
        from tasaf_payment.events import muse_event
        from notifications.adapters import tasaf_payment
        muse_event.connect(tasaf_payment.on_muse_event, dispatch_uid='notifications.tasaf_payment.muse_event')
        from tasaf_payment.events import verification_event
        verification_event.connect(tasaf_payment.on_verification_event,
                                   dispatch_uid='notifications.tasaf_payment.verification_event')
        from tasaf_payment.events import accounts_withdrawn
        accounts_withdrawn.connect(tasaf_payment.on_accounts_withdrawn,
                                   dispatch_uid='notifications.tasaf_payment.accounts_withdrawn')
        from tasaf_payment.events import gepg_answered
        gepg_answered.connect(tasaf_payment.on_gepg_answered,
                              dispatch_uid='notifications.tasaf_payment.gepg_answered')
        from tasaf_payment.events import account_check_done
        account_check_done.connect(tasaf_payment.on_account_check_done,
                                   dispatch_uid='notifications.tasaf_payment.account_check_done')
        from tasaf_payment.events import unapplied_bulk_done
        unapplied_bulk_done.connect(tasaf_payment.on_unapplied_bulk_done,
                                    dispatch_uid='notifications.tasaf_payment.unapplied_bulk_done')
        from tasaf_payment.events import gepg_unanswered
        gepg_unanswered.connect(tasaf_payment.on_gepg_unanswered,
                                dispatch_uid='notifications.tasaf_payment.gepg_unanswered')
        from tasaf_payment.events import tips_answered, tips_unanswered
        tips_answered.connect(tasaf_payment.on_tips_answered,
                              dispatch_uid='notifications.tasaf_payment.tips_answered')
        tips_unanswered.connect(tasaf_payment.on_tips_unanswered,
                                dispatch_uid='notifications.tasaf_payment.tips_unanswered')
        from tasaf_payment.events import verification_send_failed
        verification_send_failed.connect(tasaf_payment.on_verification_send_failed,
                                         dispatch_uid='notifications.tasaf_payment.verification_send_failed')
        from tasaf_payment.events import withdrawal_event
        withdrawal_event.connect(tasaf_payment.on_withdrawal_event,
                                 dispatch_uid='notifications.tasaf_payment.withdrawal_event')
        from tasaf_payment.events import disbursement_event
        disbursement_event.connect(tasaf_payment.on_disbursement_event,
                                   dispatch_uid='notifications.tasaf_payment.disbursement_event')
        from tasaf_payment.events import pre_audit_event
        pre_audit_event.connect(tasaf_payment.on_pre_audit_event,
                                dispatch_uid='notifications.tasaf_payment.pre_audit_event')
    except ImportError:
        pass
