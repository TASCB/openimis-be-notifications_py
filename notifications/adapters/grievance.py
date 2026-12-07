"""Grievance escalation notices (grievance_social_protection escalation.py).

- escalated: the owners of the new level (holders of its right whose locations cover the grievance), and the
  handler it was taken from;
- deadline near: the handler, once per deadline, a few days before it.
"""
import logging

from notifications.services import notify_on_commit

logger = logging.getLogger(__name__)

TICKET_ROUTE = '/ticket/ticket/{id}'


def _result(kwargs):
    result = kwargs.get('result')
    if not (isinstance(result, dict) and result.get('success')):
        return None
    return result.get('data') or None


def _ticket(ticket_id):
    from grievance_social_protection.models import Ticket

    return Ticket.objects.filter(id=ticket_id).select_related('attending_staff').first()


def _user(user_id):
    from core.models import User

    return User.objects.filter(id=user_id, validity_to__isnull=True).first() if user_id else None


def on_escalated(**kwargs):
    try:
        data = _result(kwargs)
        if not data:
            return
        from grievance_social_protection import escalation

        ticket = _ticket(data.get('id'))
        if ticket is None:
            return
        level = escalation.level_name(data.get('level'))
        how = 'automatically' if data.get('automatic') else 'by hand'
        body = f"{ticket.title or ticket.category or ''} — {data.get('reason') or ''}".strip(' —')
        route = TICKET_ROUTE.format(id=ticket.id)
        owners = escalation.owners(ticket, data.get('level'))
        if owners:
            notify_on_commit(
                type_code='grievance.escalated',
                subject=f'Grievance {ticket.code} escalated to {level}',
                body=body, target_route=route, source_ref=str(ticket.id),
                group_key=f'grievance.escalated:{ticket.id}:{data.get("level")}',
                recipients=owners,
            )
        handler = _user(data.get('previous_handler_id'))
        if handler is not None:
            notify_on_commit(
                type_code='grievance.escalated.handler',
                subject=f'Grievance {ticket.code} you handle was escalated to {level} {how}',
                body=body, target_route=route, source_ref=str(ticket.id),
                group_key=f'grievance.escalated.handler:{ticket.id}:{data.get("level")}',
                recipients=[handler],
            )
    except Exception:
        logger.error('notifications: grievance escalation notice failed', exc_info=True)


def on_deadline_warned(**kwargs):
    try:
        data = _result(kwargs)
        if not data:
            return
        ticket = _ticket(data.get('id'))
        handler = _user(data.get('handler_id'))
        if ticket is None or handler is None:
            return
        notify_on_commit(
            type_code='grievance.deadline_near',
            subject=f'Grievance {ticket.code} is due by {data.get("deadline")}',
            body='Resolve it by then, or it is escalated to the region.',
            target_route=TICKET_ROUTE.format(id=ticket.id), source_ref=str(ticket.id),
            group_key=f'grievance.deadline_near:{ticket.id}:{data.get("deadline")}',
            recipients=[handler],
        )
    except Exception:
        logger.error('notifications: grievance deadline notice failed', exc_info=True)
