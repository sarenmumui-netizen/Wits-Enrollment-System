from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse

from .models import (
    AcademicYear, ClassSchedule, Enrollment, EnrollmentSubject, Grade,
    Notification, Section, Semester, StudentProfile, Subject, User,
)
from .tests import PortalTestCase


class GradeManagementTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_superuser(
            username="registrar", email="registrar@example.test",
            role=User.Role.ADMIN,
        )
        self.item = EnrollmentSubject.objects.create(enrollment=self.enrollment, section=self.section)
        self.client.force_login(self.admin)

    def submit(self, model, data, obj=None):
        action = "change" if obj else "add"
        url = reverse(f"admin:portal_{model}_{action}", args=[obj.pk] if obj else [])
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, response.context and response.context["errors"])

    def test_admin_subject_term_section_schedule_and_assignment(self):
        data = dict(code="CE101", title="Statics", description="Demo mechanics",
                    lecture_units="2", laboratory_units="1", year_level=3, semester="1st")
        self.submit("subject", data)
        subject = Subject.objects.get(code="CE101")
        self.submit("subject", dict(data, lecture_units="3"), subject)
        subject.refresh_from_db()
        self.assertEqual(subject.total_units, 4)
        self.submit("academicyear", dict(label="2027-2028", starts_on="2027-08-01", ends_on="2028-05-31"))
        year = AcademicYear.objects.get(label="2027-2028")
        self.submit("semester", dict(academic_year=year.pk, term="1st"))
        semester = Semester.objects.get(academic_year=year)
        self.submit("section", dict(code="C3", subject=subject.pk, academic_year=year.pk,
                                   semester=semester.pk, cluster="C", capacity=35,
                                   faculty=self.faculty.pk, mode_of_delivery="In person"))
        section = Section.objects.get(subject=subject)
        self.submit("classschedule", dict(section=section.pk, day=1, starts_at="10:00",
                                         ends_at="11:00", room="Lab", session_type="Lecture"))
        self.assertEqual(ClassSchedule.objects.get(section=section).room, "Lab")
        self.submit("enrollment", {
            "student": self.student.pk, "academic_year": year.pk, "semester": semester.pk,
            "status": "official", "enrollment_subjects-TOTAL_FORMS": 1,
            "enrollment_subjects-INITIAL_FORMS": 0, "enrollment_subjects-0-section": section.pk,
        })
        self.assertTrue(EnrollmentSubject.objects.filter(section=section, enrollment__student=self.student).exists())
        self.client.logout()
        self.client.force_login(self.student_user)
        self.assertNotContains(self.client.get(reverse("dashboard")), "CE101")
        response = self.client.get(reverse("grades"), {"year": year.pk, "term": "1st", "show": 1})
        self.assertContains(response, "CE101")
        self.assertNotContains(response, "IT101")
        self.assertIsNone(response.context["gwa"])

    def test_delete_unassigned_subject(self):
        unused = Subject.objects.create(code="DEMO", title="Demo")
        response = self.client.post(reverse("admin:portal_subject_delete", args=[unused.pk]), {"post": "yes"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Subject.objects.filter(pk=unused.pk).exists())

    def test_duplicate_and_mismatched_assignments(self):
        alternate = self.make_section(self.subject, "ALT")
        data = {"enrollment": self.enrollment.pk, "section": alternate.pk}
        response = self.client.post(reverse("admin:portal_enrollmentsubject_add"), data)
        self.assertContains(response, "already has that subject")
        with self.assertRaises(IntegrityError), transaction.atomic():
            EnrollmentSubject.objects.create(enrollment=self.enrollment, section=alternate)
        term = Semester.objects.create(academic_year=self.year, term="2nd")
        other = Enrollment.objects.create(student=self.student, academic_year=self.year, semester=term)
        with self.assertRaises(ValidationError):
            EnrollmentSubject.objects.create(enrollment=other, section=self.section)
        self.submit("enrollmentsubject", dict(data, section=self.second_section.pk))

    def test_independent_admin_marks_and_status(self):
        data = dict(enrollment_subject=self.item.pk, midterm="3.1", final="4.8",
                    prelim="3.4", prefinal="4.2")
        self.submit("grade", data)
        grade = Grade.objects.get()
        self.assertIsNone(grade.final_grade)
        self.assertEqual(grade.status, "Pending")
        for value, status in [("2.99", "Failed"), ("3.0", "Passed"), ("5.0", "Passed"),
                              ("4.2", "Passed"), ("", "Pending")]:
            self.submit("grade", dict(data, final_grade=value), grade)
            grade.refresh_from_db()
            self.assertEqual(grade.status, status)
            self.assertEqual(grade.final_grade, Decimal(value) if value else None)
            self.assertEqual(grade.final, Decimal("4.8"))
            self.assertEqual(grade.midterm, Decimal("3.1"))
        self.assertTrue(Notification.objects.filter(user=self.student_user, title="Grade availability").exists())
        for field in ("prelim", "midterm", "prefinal", "final", "final_grade"):
            for value in ("-0.01", "5.01"):
                response = self.client.post(reverse("admin:portal_grade_change", args=[grade.pk]),
                                            {**data, field: value})
                self.assertIn(field, response.context["adminform"].form.errors)
        grade.refresh_from_db()
        self.assertIsNone(grade.final_grade)

    def test_student_dashboard_and_unit_weighting(self):
        self.second_subject.laboratory_units = Decimal("2")
        self.second_subject.save()
        second = EnrollmentSubject.objects.create(enrollment=self.enrollment, section=self.second_section)
        Grade.objects.create(enrollment_subject=self.item, final_grade=Decimal("4.8"))
        grade = Grade.objects.create(enrollment_subject=second, midterm=Decimal("3.4"))
        self.client.force_login(self.student_user)
        page = self.client.get(reverse("dashboard"))
        for text in ("IT101", "IT102", "Taylor Faculty", "C-101"):
            self.assertNotContains(page, text)
        url = reverse("grades") + "?show=1"
        self.assertEqual(self.client.get(url).context["gwa"], Decimal("4.8"))
        grade.final_grade = Decimal("2.4")
        grade.save()
        self.assertEqual(self.client.get(url).context["gwa"], Decimal("3.30"))
        self.client.post(reverse("enrollment-remove", args=[self.item.pk]))
        self.assertTrue(Grade.objects.filter(enrollment_subject=self.item).exists())

    def test_staff_without_admin_role_cannot_change_grades(self):
        from django.contrib.auth.models import Permission
        self.faculty.is_staff = True
        self.faculty.save()
        self.faculty.user_permissions.add(*Permission.objects.filter(content_type__model="grade"))
        self.client.force_login(self.faculty)
        self.assertEqual(self.client.get(reverse("admin:portal_grade_add")).status_code, 403)
        self.assertEqual(self.client.post(reverse("grade-update", args=[self.item.pk])).status_code, 403)

    def test_existing_enrollment_inline_and_duplicate_sections(self):
        url = reverse("admin:portal_enrollment_change", args=[self.enrollment.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        data = {
            "status": "draft", "enrollment_subjects-INITIAL_FORMS": 1,
            "enrollment_subjects-TOTAL_FORMS": 3, "enrollment_subjects-0-id": self.item.pk,
            "enrollment_subjects-0-section": self.section.pk,
            "enrollment_subjects-1-section": self.second_section.pk,
            "enrollment_subjects-2-section": self.make_section(self.second_subject, "ALT").pk,
        }
        self.assertContains(self.client.post(url, data), "only one section per subject")
        data["enrollment_subjects-TOTAL_FORMS"] = 2
        self.submit("enrollment", data, self.enrollment)
        self.assertEqual(self.enrollment.enrollment_subjects.count(), 2)

    def test_zero_final_counts_even_without_exam_marks(self):
        grade = Grade.objects.create(enrollment_subject=self.item, final_grade=0)
        self.assertEqual(grade.status, "Failed")
        self.client.force_login(self.student_user)
        page = self.client.get(reverse("grades"), {"show": "1"})
        self.assertEqual(page.context["gwa"], 0)
        self.assertContains(page, "Failed")
        self.assertContains(page, "0.00")

    def test_invalid_term_dates_and_negative_units(self):
        self.subject.lecture_units = -1
        with self.assertRaises(ValidationError):
            self.subject.full_clean()
        self.year.ends_on = self.year.starts_on
        with self.assertRaises(ValidationError):
            self.year.full_clean()
        with self.assertRaises(ValidationError):
            Semester(academic_year=self.year, term="2nd", is_current=True).full_clean()

    def test_dashboard_discloses_only_selected_students_term_on_request(self):
        Grade.objects.create(enrollment_subject=self.item, final_grade=Decimal("4.1"), status="Passed")
        term = Semester.objects.create(academic_year=self.year, term="2nd")
        enrollment = Enrollment.objects.create(student=self.student, academic_year=self.year, semester=term)
        section = Section.objects.create(subject=self.second_subject, semester=term,
                                         academic_year=self.year, code="DEMO")
        assignment = EnrollmentSubject.objects.create(enrollment=enrollment, section=section)
        Grade.objects.create(enrollment_subject=assignment, final_grade=Decimal("3.4"), status="Passed")
        other = StudentProfile.objects.create(user=User.objects.create_user(
            username="another", email="another@example.test"), program=self.program, student_number="DEMO-2")
        other_enrollment = Enrollment.objects.create(student=other, academic_year=self.year, semester=term)
        other_item = EnrollmentSubject.objects.create(enrollment=other_enrollment, section=section)
        Grade.objects.create(enrollment_subject=other_item, final_grade=Decimal("4.9"), status="Passed")
        self.client.logout()
        self.client.force_login(self.student_user)
        home = reverse("dashboard")
        hidden = self.client.get(home)
        self.assertContains(hidden, "WELCOME!")
        self.assertContains(hidden, reverse("grades"))
        self.assertNotContains(hidden, "IT101")
        self.assertNotContains(hidden, "Final Grade")
        query = {"year": self.year.pk, "term": "2nd", "show": "1"}
        dashboard = self.client.get(home, query)
        self.assertContains(dashboard, "WELCOME!")
        for text in ("Assigned Subjects", "Grade Details", "Final Grade", "IT102", "<table"):
            self.assertNotContains(dashboard, text)
        self.assertNotIn("rows", dashboard.context)
        page = self.client.get(reverse("grades"), query)
        self.assertContains(page, "IT102")
        self.assertNotContains(page, "IT101")
        self.assertNotContains(page, "4.90")
        self.assertContains(page, "3.40")
        self.assertContains(page, "GWA")
        self.assertEqual(page.context["gwa"], Decimal("3.4"))
        self.assertNotContains(page, "Manage grade")

    def test_admin_enrollment_controls_and_student_lock(self):
        data = {
            "enrollment_subjects-INITIAL_FORMS": 1, "enrollment_subjects-TOTAL_FORMS": 1,
            "enrollment_subjects-0-id": self.item.pk, "enrollment_subjects-0-section": self.section.pk,
        }
        for status in ("pending", "draft", "official"):
            self.submit("enrollment", dict(data, status=status, payment_completed=status == "official"),
                        self.enrollment)
            self.enrollment.refresh_from_db()
            self.assertEqual(self.enrollment.status, status)
            self.assertEqual(self.enrollment.payment_completed, status == "official")
        self.client.logout()
        self.client.force_login(self.student_user)
        page = self.client.get(reverse("enrollment"))
        self.assertContains(page, "YOU ARE NOW ENROLLED")
        self.assertContains(page, "progress-step done", count=2)
        self.assertContains(page, "DONE", count=2)
        self.assertContains(page, "IT101")
        self.assertNotContains(page, "Remove course")
        self.assertNotContains(page, "Proceed with Assessment")
        self.client.post(reverse("enrollment-add", args=[self.second_section.pk]))
        self.client.post(reverse("enrollment-remove", args=[self.item.pk]))
        self.assertEqual(list(self.enrollment.enrollment_subjects.all()), [self.item])
        dashboard = self.client.get(reverse("dashboard"))
        self.assertNotContains(dashboard, "Enrolled")
        self.assertNotContains(dashboard, "Simulated fee payment: Done")
        self.assertNotContains(dashboard, "Maximum units: 6")

    def test_admin_payment_edit_preserves_assessed_step(self):
        self.enrollment.status = Enrollment.Status.ASSESSED
        self.enrollment.save()
        self.submit("enrollment", {
            "status": "draft", "payment_completed": "on",
            "enrollment_subjects-INITIAL_FORMS": 1, "enrollment_subjects-TOTAL_FORMS": 1,
            "enrollment_subjects-0-id": self.item.pk, "enrollment_subjects-0-section": self.section.pk,
        }, self.enrollment)
        self.enrollment.refresh_from_db()
        self.assertTrue(self.enrollment.payment_completed)
        self.assertEqual(self.enrollment.status, Enrollment.Status.ASSESSED)
