from decimal import Decimal, ROUND_HALF_UP

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import Enrollment, Grade, Program, StudentLedger, StudentProfile, Subject, Transaction, User


class SampleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from secrets import token_urlsafe

        cls.password = token_urlsafe(24)
        login = User.objects.create_user("22-3361-845", "prototype@example.invalid", cls.password)
        cls.student = StudentProfile.objects.create(
            user=login, student_number=login.username, year_level=3, section="C3",
            program=Program.objects.create(code="BSCE", name="Civil Engineering"),
        )
        call_command("seed_ce_sample")
        cls.student.refresh_from_db()
        cls.admin = User.objects.create_superuser("local", "local@example.invalid", role="admin")

    def test_existing_prototype_login(self):
        login = self.student.user
        term = self.student.portal_enrollments.get(semester__is_current=True).semester
        original = dict(student=self.student, academic_year=term.academic_year, semester=term)
        Enrollment.objects.create(**original)
        StudentLedger.objects.create(**original)
        count = User.objects.count()
        call_command("seed_ce_sample")
        call_command("seed_ce_sample")
        self.assertEqual(User.objects.count(), count)
        self.assertFalse(User.objects.filter(username="DEMO-001").exists())
        response = self.client.post(reverse("login"), {"identifier": login.username, "password": self.password})
        self.assertRedirects(response, reverse("dashboard"))
        for page in ("dashboard", "profile", "announcements", "notifications", "faculty-evaluation"):
            self.assertNotContains(self.client.get(reverse(page)), "Prototype — Sample Records")
        page = self.client.get(reverse("grades"))
        self.assertEqual(page.context["student"], self.student)
        self.assertContains(page, "Passed", count=45)
        self.assertEqual(sum(t["total_units"] for t in page.context["terms"]), 118)
        self.assertEqual(len(page.context["terms"]), 5)
        self.assertTrue(all(r.section.faculty and 3 <= r.grade.final_grade <= 5
                            for t in page.context["terms"] for r in t["rows"]))
        for term in page.context["terms"]:
            semester = term["semester"]
            query = {"year": semester.academic_year_id, "term": semester.term}
            ledger = self.client.get(reverse("account"), query)
            self.assertEqual(ledger.context["totals"]["charges"], Decimal("56796.89"))
            self.assertEqual(ledger.context["totals"]["balance"], 0)
        self.assertNotContains(page, "View original local records")
        self.assertEqual(self.client.post("/records/switch/").status_code, 404)
        self.assertEqual(len(self.client.get(reverse("study-load")).context["lines"]), 8)
        self.assertTrue(StudentLedger.objects.filter(**original, is_sample=False).exists())

    def test_history(self):
        references = list(Transaction.objects.values_list("reference_number", flat=True))
        call_command("seed_ce_sample")
        self.assertEqual(references, list(Transaction.objects.values_list("reference_number", flat=True)))
        self.client.force_login(self.student.user)
        Subject.objects.create(code="OTHER", program=self.student.program, title="Other curriculum")
        self.assertContains(self.client.get(reverse("curriculum")), "45 of 45")
        page = self.client.get(reverse("grades"))
        self.assertContains(page, 'class="semester-record"', count=5)
        self.assertContains(page, 'class="semester-record" open', count=1)
        self.assertTrue(page.context["semester"].is_current)
        self.assertContains(page, "Passed", count=45)
        terms = page.context["terms"]
        self.assertEqual([t["total_units"] for t in terms], [24, 26, 22, 23, 23])
        self.assertEqual(Grade.objects.count(), 45)
        self.assertEqual(sum(t["total_units"] for t in terms), 118)
        for record in terms:
            total = sum(r.grade.final_grade * r.subject.total_units for r in record["rows"])
            expected = (total / record["total_units"]).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
            self.assertEqual(record["gwa"], expected)
            semester = record["semester"]
            params = {"year": semester.academic_year_id, "term": semester.term}
            account = self.client.get(reverse("account"), params)
            self.assertEqual(account.context["totals"]["charges"], Decimal("56796.89"))
            self.assertEqual(account.context["totals"]["balance"], 0)
            rows = account.context["transactions"]
            self.assertEqual(rows[-1].running_balance, 0)
            self.assertEqual({r.category for r in rows}, set(Transaction.CHARGES + Transaction.PAYMENTS))
            self.assertEqual(rows[3].running_balance, Decimal("56796.89"))
            self.assertContains(account, "₱56,796.89")
            self.assertNotContains(account, "Sample Cashier")
            self.assertNotContains(account, "Semester totals")
            self.assertNotContains(account, "ledger-breakdown")
            self.assertContains(self.client.get(reverse("statement"), params), "Semester totals")
            self.assertContains(account, '<h2 class="ledger-title">Student Ledger</h2>')
            self.assertContains(account, "Prototype — Sample Records", count=1)
            self.assertEqual(len(set(references)), len(references))
            for i in range(4):
                self.assertEqual(rows[2*i+4].credit + rows[2*i+5].credit,
                                 Decimal("14199.23" if i == 3 else "14199.22"))
            self.assertContains(self.client.get(reverse("statement"), params), rows[0].reference_number)
            self.assertContains(self.client.get(reverse("study-load"), params), record["rows"][0].subject.code)

    def test_admin_subjects(self):
        self.client.force_login(self.admin)
        data = dict(code="TEST", title="Sample", lecture_units=3, laboratory_units=0,
                    year_level=1, semester="1st")
        self.assertEqual(self.client.post(reverse("admin:portal_subject_add"), data).status_code, 302)
        subject = Subject.objects.get(code="TEST")
        url = reverse("admin:portal_subject_change", args=[subject.pk])
        self.assertEqual(self.client.post(url, dict(data, title="Updated")).status_code, 302)
        subject.refresh_from_db()
        self.assertEqual(subject.title, "Updated")
        url = reverse("admin:portal_subject_delete", args=[subject.pk])
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 302)
        self.assertFalse(Subject.objects.filter(code="TEST").exists())

    def test_payment_permissions_and_balance(self):
        ledger = self.student.ledgers.get(semester__is_current=True)
        data = dict(ledger=ledger.pk, transaction_date="2026-12-11", posted_date="2026-12-11",
                    category="Online Payment", details="Additional credit", reference_number="PT-TEST", credit="1.01",
                    processed_by="Angela Mae Soriano", debit="0")
        url = reverse("admin:portal_transaction_add")
        self.client.force_login(self.student.user)
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertFalse(Transaction.objects.filter(reference_number="PT-TEST").exists())
        self.assertEqual(self.client.post(reverse("grade-update", args=[Grade.objects.first().enrollment_subject_id])).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(url, dict(data, credit="-1")).status_code, 200)
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(ledger.balance, Decimal("-1.01"))
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertEqual(self.client.post(url, dict(data, reference_number="", debit="5")).status_code, 200)
        pk = Transaction.objects.get(reference_number="PT-TEST").pk
        self.client.post(reverse("admin:portal_transaction_change", args=[pk]), dict(data, credit="2"))
        self.assertEqual(ledger.balance, -2)
        change = reverse("admin:portal_transaction_change", args=[pk])
        self.assertEqual(self.client.post(change, dict(data, reference_number="", processed_by="Joshua Miguel Flores")).status_code, 302)
        updated = Transaction.objects.get(pk=pk)
        self.assertRegex(updated.reference_number, r"^PT-[A-F0-9]{16}$")
        self.assertEqual(updated.processed_by, "Joshua Miguel Flores")
        self.client.post(reverse("admin:portal_transaction_delete", args=[pk]), {"post": "yes"})
        self.assertEqual(ledger.balance, 0)

    def test_admin_display_name_is_shared_and_does_not_change_records(self):
        student = self.student
        login = student.user
        credentials = (login.username, login.password)
        grades = list(Grade.objects.order_by("pk").values())
        payments = list(Transaction.objects.order_by("pk").values())
        self.client.force_login(self.admin)
        url = reverse("admin:portal_studentprofile_change", args=[student.pk])
        self.assertContains(self.client.get(url), "Full Name")
        self.assertContains(self.client.get(reverse("admin:portal_studentprofile_changelist")), "Full Name")
        result = self.client.post(url, {
            "sample_display_name": "Jamie Example", "program": student.program_id,
            "section": student.section, "year_level": student.year_level,
            "admission_status": student.admission_status, "curriculum_year": student.curriculum_year,
            "_save": "Save",
        })
        self.assertEqual(result.status_code, 302)
        login.refresh_from_db()
        self.assertTrue((login.username, login.password) == credentials)
        self.assertEqual((login.first_name, login.last_name), ("Jamie", "Example"))
        self.client.force_login(login)
        self.assertContains(self.client.get(reverse("profile")), 'Full Name<input readonly value="Jamie Example">')
        for page in ("dashboard", "profile", "grades", "account", "study-load", "statement"):
            response = self.client.get(reverse(page))
            header, content = response.content.decode().split("</header>", 1)
            self.assertIn("Jamie Example", header, page)
            if page != "dashboard":
                self.assertIn("Jamie Example", content.split("<main", 1)[1], page)
            self.assertNotContains(response, "Alex Example")
            self.assertContains(response, "Prototype — Sample Records",
                                count=0 if page in ("dashboard", "profile") else 1)
        self.client.post(reverse("profile"), {"contact_number": "555", "sample_display_name": "Changed"})
        student.refresh_from_db()
        self.assertEqual(student.display_name, "Jamie Example")
        self.assertEqual(list(Grade.objects.order_by("pk").values()), grades)
        self.assertEqual(list(Transaction.objects.order_by("pk").values()), payments)

    def test_users_admin_replaces_stale_alias_on_every_page(self):
        login = self.student.user
        credentials = login.username, login.password
        self.student.sample_display_name = "Previous Alias"
        self.student.save(update_fields=["sample_display_name"])
        self.client.force_login(self.admin)
        url = reverse("admin:portal_user_change", args=[login.pk])
        data = {
            "username": login.username, "email": login.email, "role": login.role,
            "first_name": "Riley Jean", "last_name": "De Luna", "is_active": "on",
            "date_joined_0": "2026-01-01", "date_joined_1": "10:00:00", "_save": "Save",
        }
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.student.refresh_from_db()
        login.refresh_from_db()
        self.assertEqual(self.student.sample_display_name, "Riley Jean De Luna")
        self.assertTrue((login.username, login.password) == credentials)
        self.client.force_login(login)
        for page in ("dashboard", "profile", "grades", "account", "study-load"):
            response = self.client.get(reverse(page))
            header, content = response.content.decode().split("</header>", 1)
            self.assertIn("Riley Jean De Luna", header, page)
            if page != "dashboard":
                self.assertIn("Riley Jean De Luna", content.split("<main", 1)[1], page)
            self.assertNotContains(response, "Previous Alias")
            self.assertContains(response, "Prototype — Sample Records",
                                count=0 if page in ("dashboard", "profile") else 1)

    def test_mixed_profile_alias_cannot_overwrite_underlying_name(self):
        student = self.student
        user = student.user
        user.first_name = "Separate"
        user.last_name = "Identity"
        user.save(update_fields=["first_name", "last_name"])
        term = student.portal_enrollments.first().semester
        Enrollment.objects.create(student=student, semester=term, academic_year=term.academic_year)
        self.assertNotIn("Separate", student.display_name)
        self.client.force_login(self.admin)
        result = self.client.post(reverse("admin:portal_studentprofile_change", args=[student.pk]), {
            "sample_display_name": "Casey Example", "program": student.program_id,
            "section": student.section, "year_level": student.year_level,
            "admission_status": student.admission_status, "curriculum_year": student.curriculum_year,
            "_save": "Save",
        })
        self.assertEqual(result.status_code, 302)
        student.refresh_from_db()
        user.refresh_from_db()
        self.assertEqual(student.display_name, "Casey Example")
        self.assertEqual(user.get_full_name(), "Separate Identity")
