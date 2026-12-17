from io import StringIO
from secrets import token_urlsafe
from unittest.mock import patch

from django.contrib.auth.hashers import identify_hasher
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from hosted_login import check_target
from portal.models import User
from portal.management.commands.seed_ce_sample import PROTOTYPE_LOGIN

COMMAND = "portal.management.commands.create_classroom_account"


@override_settings(DEBUG=False, SESSION_COOKIE_SECURE=True, CSRF_COOKIE_SECURE=True,
                   ALLOWED_HOSTS=["classroom.example.org"],
                   CSRF_TRUSTED_ORIGINS=["https://classroom.example.org"])
class ClassroomLoginTests(TestCase):
    def provision(self, kind):
        secret = token_urlsafe(36)
        with patch(COMMAND + ".hidden_input", return_value=secret):
            call_command("create_classroom_account", kind, stdout=StringIO())
        return secret

    def test_secure_student_session_and_csrf(self):
        secret = token_urlsafe(36)
        with patch(COMMAND + ".hidden_input", return_value=secret):
            call_command("prototype_login", "setup", stdout=StringIO())
        user = User.objects.get(username=PROTOTYPE_LOGIN)
        with patch("portal.management.commands.prototype_login.hidden_input", return_value=secret):
            call_command("prototype_login", "verify", stdout=StringIO())
        with patch("portal.management.commands.prototype_login.hidden_input", return_value=token_urlsafe()):
            with self.assertRaises(CommandError):
                call_command("prototype_login", "verify", stdout=StringIO())
        with patch(COMMAND + ".hidden_input", return_value=secret):
            call_command("auth_status", verify="student", stdout=StringIO())
        self.assertTrue(user.check_password(secret))
        self.assertTrue(identify_hasher(user.password))
        self.assertFalse(user.is_staff)
        client = Client(enforce_csrf_checks=True, HTTP_HOST="classroom.example.org")
        login_url = reverse("login")
        page = client.get(login_url, secure=True)
        self.assertTrue(page.cookies["csrftoken"]["secure"])
        data = {"identifier": user.student_profile.student_number, "password": secret}
        origin = "https://classroom.example.org"
        self.assertEqual(client.post(login_url, data, secure=True, HTTP_ORIGIN=origin).status_code, 403)
        data["csrfmiddlewaretoken"] = client.cookies["csrftoken"].value
        self.assertEqual(client.post(login_url, data, secure=True,
                                     HTTP_ORIGIN="https://other.example.org").status_code, 403)
        response = client.post(login_url, data, secure=True, HTTP_ORIGIN=origin)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.cookies["sessionid"]["secure"])
        self.assertTrue(response.cookies["sessionid"]["httponly"])
        dashboard = client.get(reverse("dashboard"), secure=True)
        self.assertNotContains(dashboard, "Prototype — Sample Records")
        grades = client.get(reverse("grades"), secure=True)
        self.assertContains(grades, "Passed", count=45)
        self.assertEqual(len(grades.context["terms"]), 5)
        self.assertEqual(sum(t["total_units"] for t in grades.context["terms"]), 118)
        for record in grades.context["terms"]:
            semester = record["semester"]
            account = client.get(reverse("account"), {"year": semester.academic_year_id,
                                 "term": semester.term}, secure=True)
            self.assertEqual(str(account.context["totals"]["charges"]), "56796.89")
            self.assertEqual(account.context["totals"]["balance"], 0)
            self.assertContains(account, "Prototype — Sample Records", count=1)
        self.assertEqual(client.get(reverse("admin:index"), secure=True).status_code, 302)

    def test_fill_empty_preserves_login_and_prevents_duplicates(self):
        from portal.models import Program, StudentProfile
        student = User.objects.create_user(username="CLASS-DEMO-01", email="class-demo-01@example.invalid",
                                           password=token_urlsafe())
        profile = StudentProfile.objects.create(user=student, student_number=student.username,
                                                program=Program.objects.create(code="BSCE", name="Civil"),
                                                use_sample_records=True)
        before = student.password
        call_command("create_classroom_account", "student", "--fill-empty", stdout=StringIO())
        student.refresh_from_db()
        self.assertTrue(before == student.password)
        self.assertEqual(profile.portal_ledgers.count(), 5)
        with self.assertRaises(CommandError):
            call_command("create_classroom_account", "student", "--fill-empty", stdout=StringIO())

    def test_admin_and_repeated_creation(self):
        secret = self.provision("admin")
        with self.assertRaises(CommandError):
            self.provision("admin")
        admin = User.objects.get(username="classroom-admin")
        self.assertTrue(admin.is_superuser and admin.is_staff and admin.check_password(secret))
        client = Client(enforce_csrf_checks=True, HTTP_HOST="classroom.example.org")
        client.get(reverse("admin:login"), secure=True)
        response = client.post(reverse("admin:login"), {
            "username": admin.username, "password": secret,
            "csrfmiddlewaretoken": client.cookies["csrftoken"].value,
        }, secure=True, HTTP_ORIGIN="https://classroom.example.org")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(client.get(reverse("admin:index"), secure=True).status_code, 200)

    def test_conflicting_catalog_rolls_back_provisioning(self):
        from portal.models import Subject

        Subject.objects.create(code="CE131", title="Unrelated course")
        with self.assertRaises(CommandError):
            self.provision("student")
        self.assertFalse(User.objects.exists())
        self.assertEqual(Subject.objects.get(code="CE131").title, "Unrelated course")

    def test_disabled_password_and_anonymous_report(self):
        secret = self.provision("student")
        student = User.objects.get(username="CLASS-DEMO-01")
        student.set_unusable_password()
        student.save()
        client = Client(HTTP_HOST="classroom.example.org")
        self.assertFalse(client.login(username=student.username, password=secret))
        output = StringIO()
        call_command("auth_status", stdout=output)
        self.assertIn("Active accounts with disabled passwords: 1", output.getvalue())
        self.assertIn("Sample student login candidates: 0", output.getvalue())
        self.assertNotIn(student.username, output.getvalue())
        self.assertNotIn(student.password, output.getvalue())

    def test_prototype_rename_and_safe_rerun(self):
        self.provision("student")
        old = User.objects.get(username="CLASS-DEMO-01")
        ledger_ids = list(old.student_profile.ledgers.values_list("pk", flat=True))
        with self.assertRaises(CommandError):
            call_command("prototype_login", "setup", stdout=StringIO())
        password = token_urlsafe(36)
        with patch(COMMAND + ".hidden_input", return_value=password):
            call_command("prototype_login", "setup", "--reuse-demo", stdout=StringIO())
        account = User.objects.get(username=PROTOTYPE_LOGIN)
        self.assertEqual(account.pk, old.pk)
        self.assertTrue(account.check_password(password))
        original_hash = account.password
        profile = account.student_profile
        profile.sample_display_name = "Sam Example"
        profile.save(update_fields=["sample_display_name"])
        with patch(COMMAND + ".hidden_input") as prompt:
            call_command("prototype_login", "setup", stdout=StringIO())
            prompt.assert_not_called()
        account.refresh_from_db()
        self.assertTrue(account.password == original_hash)
        self.assertEqual(account.student_profile.display_name, "Sam Example")
        self.assertEqual(list(account.student_profile.ledgers.values_list("pk", flat=True)), ledger_ids)
        self.assertEqual(User.objects.filter(role="student").count(), 1)

    def test_prototype_never_overwrites_unrelated_user(self):
        existing = User.objects.create_user(PROTOTYPE_LOGIN, "other@example.invalid", token_urlsafe())
        with self.assertRaises(CommandError):
            call_command("prototype_login", "setup", stdout=StringIO())
        self.assertTrue(User.objects.get(pk=existing.pk).password == existing.password)

    def test_hosted_cli_rejects_local_fallback_and_wrong_hosts(self):
        with self.assertRaises(ImproperlyConfigured):
            check_target("")
        for host in ("localhost", "127.0.0.1", "db.example.supabase.co.invalid"):
            with self.assertRaises(CommandError):
                check_target(f"postgresql://role:{token_urlsafe()}@{host}/postgres")
        host = "test.pooler.supabase.com"
        config = check_target(f"postgresql://role.project:{token_urlsafe()}@{host}/postgres")
        self.assertEqual(config["HOST"], host)
        self.assertEqual(config["OPTIONS"]["sslmode"], "require")

    def test_status_only_and_password_prompt_cancelled(self):
        report = StringIO()
        call_command("prototype_login", "status", stdout=report)
        self.assertIn("Requested login absent", report.getvalue())
        self.assertFalse(User.objects.exists())
        with patch(COMMAND + ".hidden_input", side_effect=[token_urlsafe(), token_urlsafe()]):
            with self.assertRaises(CommandError):
                call_command("prototype_login", "setup", stdout=StringIO())
        self.assertFalse(User.objects.exists())

    def test_cancelled_confirmation_and_retry(self):
        secret = token_urlsafe(30)
        out = StringIO()
        with patch(COMMAND + ".hidden_input", side_effect=[secret, CommandError("Cancelled")]):
            with self.assertRaises(CommandError):
                call_command("prototype_login", "setup", stdout=out)
        self.assertFalse(User.objects.exists())
        self.assertIn("First entry received", out.getvalue())
        self.assertFalse(secret in out.getvalue())

    def test_interrupt_during_seeding_then_retry(self):
        from portal.management.commands.seed_ce_sample import create_ledger
        from portal.models import Enrollment, Transaction
        secret = token_urlsafe(30)
        out = StringIO()

        def interrupted(*args):
            create_ledger(*args)
            raise KeyboardInterrupt

        with patch(COMMAND + ".hidden_input", return_value=secret):
            with patch("portal.management.commands.seed_ce_sample.create_ledger", interrupted):
                with self.assertRaises(KeyboardInterrupt):
                    call_command("prototype_login", "setup", stdout=out)
            self.assertFalse(User.objects.exists())
            self.assertFalse(Enrollment.objects.exists())
            self.assertFalse(Transaction.objects.exists())
            self.assertNotIn("transaction committed", out.getvalue())
            call_command("prototype_login", "setup", stdout=out)
        self.assertEqual(User.objects.filter(role="student").count(), 1)
        self.assertEqual(Enrollment.objects.count(), 5)
        self.assertEqual(Transaction.objects.count(), 60)
        self.assertIn("Confirmation received", out.getvalue())
        self.assertIn("semester 5 of 5", out.getvalue())
        self.assertIn("transaction committed", out.getvalue())
        self.assertFalse(secret in out.getvalue())
