import logging

from notifications.adapters.case_management import _actor, _data, _location_ids, _succeeded
from notifications.services import notify_on_commit

logger = logging.getLogger(__name__)

SESSION_ROUTE = '/communitySessions/session/{id}'


def _for_session(handler):
    def bound(**kwargs):
        try:
            from community_session.models import CommunitySession
            if not _succeeded(kwargs.get('result')):
                return
            session = CommunitySession.objects.select_related('location', 'submitted_by').filter(
                id=_data(kwargs['result']).get('id')).first()
            if session:
                handler(session, _actor(kwargs))
        except Exception:
            logger.exception('notifications: community session adapter failed')
    return bound


def _tell(type_code, session, actor, subject, body=None, key='', **audience):
    notify_on_commit(
        type_code=type_code,
        subject=subject,
        body=body or f"{session.location.name}, {session.planned_date.strftime('%d/%m/%Y')}",
        target_route=SESSION_ROUTE.format(id=session.id),
        source_ref=str(session.id),
        group_key=f'{type_code}:{session.id}{key}',
        actor=actor,
        **audience,
    )


@_for_session
def on_session_saved(session, actor):
    """A planned session has nobody to run it."""
    if session.status == 'PLANNED' and not session.facilitators.filter(is_deleted=False).exists():
        _tell('community_session.no_facilitator', session, actor, f'Assign a facilitator — session {session.code}',
              location_ids=_location_ids(session))


@_for_session
def on_submitted(session, actor):
    _tell('community_session.submitted', session, actor, f'Review the attendance — session {session.code}',
          key=f':{session.submitted_at:%Y%m%d%H%M%S}', location_ids=_location_ids(session))


@_for_session
def on_reviewed(session, actor):
    """Accepted or sent back: nobody has to review it any more."""
    from django.utils import timezone
    from notifications.models import Notification
    Notification.objects.filter(
        type__code='community_session.submitted', source_ref=str(session.id), is_read=False,
    ).update(is_read=True, read_at=timezone.now())
    if session.status == 'RETURNED':
        _tell('community_session.returned', session, actor, f'Session {session.code} was sent back',
              body=f'Reason: {session.status_reason}', key=f':{session.submitted_at:%Y%m%d%H%M%S}',
              subject_user=session.submitted_by)
