"""Grievance notices. "Staff for the place" are holders of a right whose locations cover the grievance's place
(grievance_social_protection audience.py); nobody is told about their own action.

- filed: staff who can assign a handler (127008); a Critical or High one also those who approve sensitive
  closures (127007);
- assigned: the new handler, and the one it was taken from;
- resolved: staff who confirm and close (127011);
- sent back, reopened, commented on by someone else: the handler;
- closed: the handler and whoever resolved it;
- escalated: the owners of the new level and the handler it was taken from (escalation.py);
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


SENSITIVE_PRIORITIES = ('Critical', 'High')


def _actor(kwargs):
    return getattr(kwargs.get('cls_'), 'user', None)


def _call_data(kwargs):
    """The ``obj_data`` the service method was called with."""
    data = kwargs.get('data') or []
    args = data[0] if len(data) > 0 else ()
    return (args[0] if args else None) or {}


def _succeeded(kwargs):
    result = kwargs.get('result')
    return isinstance(result, dict) and result.get('success')


def _right(key):
    from grievance_social_protection.apps import TicketConfig

    perms = TicketConfig.permissions(key)
    return perms[0] if perms else None


def _without(users, actor):
    actor_id = getattr(actor, 'id', None)
    seen, kept = set(), []
    for user in users:
        if user is None or user.id == actor_id or user.id in seen:
            continue
        seen.add(user.id)
        kept.append(user)
    return kept


def _staff(ticket, key):
    from grievance_social_protection.audience import staff_for_ticket

    return staff_for_ticket(ticket, _right(key))


def _tell(type_code, ticket, recipients, subject, body='', key=''):
    if not recipients:
        return
    notify_on_commit(
        type_code=type_code, subject=subject, body=body,
        target_route=TICKET_ROUTE.format(id=ticket.id), source_ref=str(ticket.id),
        group_key=f'{type_code}:{ticket.id}:{key}' if key else '', recipients=recipients,
    )


def _about(ticket):
    return ticket.title or ticket.category or ''


def on_filed(**kwargs):
    try:
        if not _succeeded(kwargs):
            return
        ticket = _ticket((kwargs['result'].get('data') or {}).get('id'))
        if ticket is None:
            return
        actor = _actor(kwargs)
        _tell('grievance.assigned', ticket, _without([ticket.attending_staff], actor),
              f'Grievance {ticket.code} is assigned to you', _about(ticket), key='filed')
        _tell('grievance.filed', ticket, _without(_staff(ticket, 'gql_mutation_assign_tickets_perms'), actor),
              f'New grievance {ticket.code} to assign', _about(ticket), key='filed')
        if ticket.priority in SENSITIVE_PRIORITIES:
            _tell('grievance.filed.sensitive', ticket,
                  _without(_staff(ticket, 'gql_mutation_approve_sensitive_closure_perms'), actor),
                  f'Sensitive grievance {ticket.code} filed ({ticket.priority})', _about(ticket), key='filed')
    except Exception:
        logger.error('notifications: grievance filed notice failed', exc_info=True)


def on_updated(**kwargs):
    """Assignment: compares the handler before and after this update in the ticket's history."""
    try:
        if not _succeeded(kwargs):
            return
        ticket = _ticket((kwargs['result'].get('data') or {}).get('id'))
        if ticket is None:
            return
        handlers = list(
            ticket.history.order_by('-history_date').values_list('attending_staff_id', flat=True)[:2]
        )
        if len(handlers) < 2 or handlers[0] == handlers[1]:
            return
        actor = _actor(kwargs)
        new, old = _user(handlers[0]), _user(handlers[1])
        stamp = str(ticket.date_updated or '')
        _tell('grievance.assigned', ticket, _without([new], actor),
              f'Grievance {ticket.code} is assigned to you', _about(ticket), key=stamp)
        _tell('grievance.unassigned', ticket, _without([old], actor),
              f'Grievance {ticket.code} was given to another handler', _about(ticket), key=stamp)
    except Exception:
        logger.error('notifications: grievance assignment notice failed', exc_info=True)


def _action_ticket(kwargs):
    if not _succeeded(kwargs):
        return None
    return _ticket(_call_data(kwargs).get('id'))


def on_resolved(**kwargs):
    try:
        ticket = _action_ticket(kwargs)
        if ticket is None:
            return
        _tell('grievance.resolved', ticket,
              _without(_staff(ticket, 'gql_mutation_close_tickets_perms'), _actor(kwargs)),
              f'Grievance {ticket.code} is resolved: confirm it with the complainant', _about(ticket),
              key=str(ticket.date_updated or ''))
    except Exception:
        logger.error('notifications: grievance resolved notice failed', exc_info=True)


def on_sent_back(**kwargs):
    try:
        ticket = _action_ticket(kwargs)
        if ticket is None:
            return
        reason = (_call_data(kwargs).get('reason') or '').strip()
        _tell('grievance.sent_back', ticket, _without([ticket.attending_staff], _actor(kwargs)),
              f'Grievance {ticket.code} was sent back to In progress', reason or _about(ticket),
              key=str(ticket.date_updated or ''))
    except Exception:
        logger.error('notifications: grievance sent-back notice failed', exc_info=True)


def on_reopened(**kwargs):
    try:
        ticket = _action_ticket(kwargs)
        if ticket is None:
            return
        _tell('grievance.reopened', ticket, _without([ticket.attending_staff], _actor(kwargs)),
              f'Grievance {ticket.code} was reopened', _about(ticket), key=str(ticket.date_updated or ''))
    except Exception:
        logger.error('notifications: grievance reopened notice failed', exc_info=True)


def on_closed(**kwargs):
    try:
        ticket = _action_ticket(kwargs)
        if ticket is None:
            return
        from core.models import User

        resolver_name = ((ticket.json_ext or {}).get('resolution') or {}).get('resolved_by')
        resolver = User.objects.filter(username=resolver_name, validity_to__isnull=True).first() \
            if resolver_name else None
        _tell('grievance.closed', ticket, _without([ticket.attending_staff, resolver], _actor(kwargs)),
              f'Grievance {ticket.code} is closed', _about(ticket), key=str(ticket.date_updated or ''))
    except Exception:
        logger.error('notifications: grievance closed notice failed', exc_info=True)


def on_commented(**kwargs):
    try:
        if not _succeeded(kwargs):
            return
        data = kwargs['result'].get('data') or {}
        ticket = _ticket(data.get('ticket'))
        if ticket is None or ticket.attending_staff is None:
            return
        actor = _actor(kwargs)
        if str(data.get('commenter_id') or '') == str(ticket.attending_staff_id):
            return
        text = (data.get('comment') or '').strip()
        _tell('grievance.commented', ticket, _without([ticket.attending_staff], actor),
              f'New comment on grievance {ticket.code}', text[:300], key=str(data.get('id') or ''))
    except Exception:
        logger.error('notifications: grievance comment notice failed', exc_info=True)
