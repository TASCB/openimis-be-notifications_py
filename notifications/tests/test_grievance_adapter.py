from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from notifications.adapters import grievance

ACTOR = SimpleNamespace(id='actor', username='actor')
HANDLER = SimpleNamespace(id='handler', username='handler')
OTHER = SimpleNamespace(id='other', username='other')


def _ticket(**kw):
    return SimpleNamespace(**{'id': 't-1', 'code': 'GRS1', 'title': 'Payment not received', 'category': 'Payments',
                              'priority': 'Low', 'attending_staff': HANDLER, 'attending_staff_id': HANDLER.id,
                              'date_updated': '2026-12-07', 'json_ext': {}, **kw})


class GrievanceNoticesTest(SimpleTestCase):
    def _run(self, handler, ticket=None, staff=(), success=True, data=None, result_data=None):
        with mock.patch.object(grievance, '_ticket', return_value=ticket or _ticket()), \
                mock.patch.object(grievance, '_staff', return_value=list(staff)), \
                mock.patch.object(grievance, 'notify_on_commit') as notify:
            handler(cls_=SimpleNamespace(user=ACTOR), data=[(data or {'id': 't-1'},), {}],
                    result={'success': success, 'data': result_data or {'id': 't-1'}})
        return notify

    def calls(self, notify):
        return [(c.kwargs['type_code'], [u.id for u in c.kwargs['recipients']]) for c in notify.call_args_list]

    def test_filed_tells_the_assigners_and_for_a_sensitive_one_the_approvers_not_the_actor(self):
        notify = self._run(grievance.on_filed, _ticket(priority='High', attending_staff=None),
                           staff=[ACTOR, OTHER])
        self.assertEqual(self.calls(notify), [('grievance.filed', ['other']), ('grievance.filed.sensitive', ['other'])])
        self.assertEqual(notify.call_args.kwargs['target_route'], '/ticket/ticket/t-1')

    def test_filed_with_a_handler_tells_the_handler(self):
        notify = self._run(grievance.on_filed, staff=[])
        self.assertEqual(self.calls(notify), [('grievance.assigned', ['handler'])])

    def test_resolved_tells_who_can_confirm_and_close(self):
        notify = self._run(grievance.on_resolved, staff=[OTHER, ACTOR])
        self.assertEqual(self.calls(notify), [('grievance.resolved', ['other'])])

    def test_sent_back_tells_the_handler_why(self):
        notify = self._run(grievance.on_sent_back, data={'id': 't-1', 'reason': ' Not confirmed '})
        self.assertEqual(self.calls(notify), [('grievance.sent_back', ['handler'])])
        self.assertEqual(notify.call_args.kwargs['body'], 'Not confirmed')

    def test_reopened_tells_the_handler_but_not_when_the_handler_did_it(self):
        self.assertEqual(self.calls(self._run(grievance.on_reopened)), [('grievance.reopened', ['handler'])])
        mine = _ticket(attending_staff=ACTOR, attending_staff_id=ACTOR.id)
        self.assertEqual(self.calls(self._run(grievance.on_reopened, mine)), [])

    def test_a_refused_action_tells_nobody(self):
        self.assertEqual(self.calls(self._run(grievance.on_resolved, staff=[OTHER], success=False)), [])

    def test_a_comment_tells_the_handler_unless_the_handler_wrote_it(self):
        notify = self._run(grievance.on_commented, result_data={'id': 'c-1', 'ticket': 't-1', 'comment': 'Call',
                                                                'commenter_id': 'actor'})
        self.assertEqual(self.calls(notify), [('grievance.commented', ['handler'])])
        notify = self._run(grievance.on_commented, result_data={'id': 'c-2', 'ticket': 't-1', 'comment': 'Done',
                                                                'commenter_id': 'handler'})
        self.assertEqual(self.calls(notify), [])

    def test_closed_tells_the_handler_and_the_resolver_once(self):
        resolver = SimpleNamespace(id='resolver', username='resolver')
        users = mock.MagicMock()
        users.filter.return_value.first.return_value = resolver
        with mock.patch('core.models.User.objects', users):
            notify = self._run(grievance.on_closed, _ticket(json_ext={'resolution': {'resolved_by': 'resolver'}}))
        self.assertEqual(self.calls(notify), [('grievance.closed', ['handler', 'resolver'])])
