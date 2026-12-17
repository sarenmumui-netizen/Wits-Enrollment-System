from io import StringIO
from secrets import token_urlsafe
from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from portal.models import User

MODULE = "portal.management.commands.hosted_admin"
PROMPT = "portal.management.commands.create_classroom_account.hidden_input"


@override_settings(DEBUG=False)
class HostedAdminTests(TestCase):
    def run_admin(self, action, password, confirmation="CREATE schooladmin"):
        output = StringIO()
        with patch(MODULE + ".require_hosted_database"), patch("builtins.input", return_value=confirmation), \
                patch(PROMPT, return_value=password), patch(MODULE + ".hidden_input", return_value=password):
            call_command("hosted_admin", action, stdout=output)
        self.assertFalse(password in output.getvalue())
        return output.getvalue()

    def test_refuses_local_sqlite(self):
        with self.assertRaisesMessage(CommandError, "Requires Supabase"):
            call_command("hosted_admin", "setup")
        self.assertFalse(User.objects.exists())

    def test_create_verify_and_login(self):
        password = token_urlsafe(32)
        self.assertIn("absent", self.run_admin("status", password))
        self.assertIn("Admin accepted", self.run_admin("setup", password))
        account = User.objects.get(username="schooladmin")
        self.assertTrue(account.is_staff and account.is_active and account.is_superuser)
        self.assertEqual(account.role, User.Role.ADMIN)
        self.assertTrue(account.check_password(password))
        self.assertIn("Admin accepted", self.run_admin("verify", password))
        with self.assertRaises(CommandError):
            self.run_admin("verify", token_urlsafe())
        response = self.client.post(reverse("admin:login"), {
            "username": account.username, "password": password,
        }, secure=True)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get(reverse("admin:index"), secure=True).status_code, 200)
        with self.assertRaisesMessage(CommandError, "Cancelled"):
            self.run_admin("setup", token_urlsafe())
        self.assertEqual(User.objects.count(), 1)

    def test_explicit_reset_preserves_email_and_pk(self):
        admin = User.objects.create_user("schooladmin", "admin@example.invalid",
                                         role=User.Role.ADMIN, is_active=False)
        secret = token_urlsafe()
        self.run_admin("setup", secret, "RESET schooladmin")
        admin.refresh_from_db()
        self.assertTrue(admin.is_staff and admin.is_active and admin.is_superuser)
        self.assertTrue(admin.check_password(secret))
        self.assertEqual(admin.email, "admin@example.invalid")
        self.assertEqual(User.objects.count(), 1)

    def test_rejects_student_and_case_conflicts(self):
        user = User.objects.create_user("schooladmin", "student@example.invalid")
        with self.assertRaises(CommandError):
            self.run_admin("setup", token_urlsafe(), "RESET schooladmin")
        user.refresh_from_db()
        self.assertFalse(user.is_staff or user.is_superuser)
        user.username = "SchoolAdmin"
        user.save()
        with self.assertRaises(CommandError):
            self.run_admin("setup", token_urlsafe())
        self.assertEqual(User.objects.count(), 1)
