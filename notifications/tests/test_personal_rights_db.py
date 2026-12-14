from django.apps import apps
from django.test import TestCase

from core.models import Role, RoleRight
from notifications.apps import PERSONAL_RIGHTS, _seed_personal_rights


class PersonalRightsTest(TestCase):
    """A role created after migration 0004 still gets the bell."""

    def test_a_new_role_gets_the_personal_rights(self):
        role = Role.objects.create(name='Late role', is_system=0, is_blocked=False, audit_user_id=1)
        _seed_personal_rights(apps)
        _seed_personal_rights(apps)
        rights = RoleRight.objects.filter(role=role, validity_to__isnull=True).values_list('right_id', flat=True)
        self.assertEqual(sorted(rights), sorted(PERSONAL_RIGHTS))
