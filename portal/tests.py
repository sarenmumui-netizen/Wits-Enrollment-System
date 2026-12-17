from secrets import token_urlsafe
from datetime import date, time
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .models import (
    AcademicYear, ClassSchedule, Enrollment, EnrollmentSubject, FacultyEvaluation, Grade,
    Notification, Prerequisite, Program, Section, Semester, StudentLedger, StudentProfile, Subject, User,
)


class PortalTestCase(TestCase):
    def setUp(self):
        self.program = Program.objects.create(code="BSIT", name="Information Technology", maximum_units=6)
        self.year = AcademicYear.objects.create(
            label="2026-2027", starts_on=date(2026, 8, 1), ends_on=date(2027, 5, 31), is_current=True
        )
        self.semester = Semester.objects.create(
            academic_year=self.year, term=Semester.Term.FIRST, is_current=True
        )
        self.login_password = token_urlsafe(32)
        self.student_user = User.objects.create_user(
            username="student", email="student@example.test", password=self.login_password,
            first_name="Sam", last_name="Student", role=User.Role.STUDENT,
        )
        self.student = StudentProfile.objects.create(
            user=self.student_user, student_number="2026-0001", program=self.program,
            year_level=1, section="A",
        )
        self.faculty = User.objects.create_user(
            username="faculty", email="faculty@example.test",
            first_name="Taylor", last_name="Faculty", role=User.Role.FACULTY,
        )
        self.other_faculty = User.objects.create_user(
            username="otherfaculty", email="other@example.test",
            role=User.Role.FACULTY,
        )
        self.subject = Subject.objects.create(code="IT101", title="Computing", lecture_units=Decimal("3"))
        self.second_subject = Subject.objects.create(code="IT102", title="Programming", lecture_units=Decimal("3"))
        self.section = self.make_section(self.subject, "A", self.faculty)
        self.second_section = self.make_section(self.second_subject, "B", self.faculty, day=1)
        self.enrollment = Enrollment.objects.create(
            student=self.student, academic_year=self.year, semester=self.semester,
        )
        self.client.force_login(self.student_user)

    def make_section(self, subject, code, faculty=None, day=0, start=time(8, 0), end=time(10, 0)):
        section = Section.objects.create(
            code=code, subject=subject, academic_year=self.year, semester=self.semester,
            faculty=faculty, cluster="A",
        )
        ClassSchedule.objects.create(section=section, day=day, starts_at=start, ends_at=end, room="C-101")
        return section


class AuthenticationAndPrivacyTests(PortalTestCase):
    def test_login_page_uses_demo_contact_and_clear_entries_resets_form(self):
        self.client.logout()
        response = self.client.get(reverse("login"))
        self.assertContains(response, 'type="reset"')
        self.assertContains(response, "portal-help@example.test")
        self.assertNotContains(response, "admin.wits@cit.edu")

    def test_student_pages_render(self):
        for route in (
            "dashboard", "profile", "grades", "account", "schedule", "enrollment",
            "curriculum", "faculty-evaluation", "announcements", "notifications",
            "study-load", "statement",
        ):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 200)

    def test_current_grades_are_expanded_by_default(self):
        EnrollmentSubject.objects.create(enrollment=self.enrollment, section=self.section)
        Grade.objects.create(
            enrollment_subject=self.enrollment.enrollment_subjects.get(),
            final_grade=Decimal("4.2"), status="Passed",
        )
        initial = self.client.get(reverse("grades"))
        self.assertContains(initial, "Course Code")
        self.assertContains(initial, 'class="semester-record" open')
        shown = self.client.get(reverse("grades"), {"year": self.year.pk, "term": "1st", "show": "1"})
        self.assertContains(shown, "Course Code")
        self.assertContains(shown, "IT101")

    def test_student_can_login_with_student_number_and_password(self):
        self.client.logout()
        response = self.client.post(reverse("login"), {"identifier": "2026-0001", "password": self.login_password})
        self.assertRedirects(response, reverse("dashboard"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.student_user.pk)

    def test_invalid_password_does_not_authenticate(self):
        self.client.logout()
        response = self.client.post(reverse("login"), {"identifier": "student@example.test", "password": token_urlsafe(32)})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_student_cannot_access_faculty_grade_management(self):
        response = self.client.get(reverse("faculty-classes"))
        self.assertEqual(response.status_code, 403)

    def test_grade_view_contains_only_the_authenticated_students_courses(self):
        other_user = User.objects.create_user(
            username="otherstudent", email="otherstudent@example.test",
            first_name="Other", role=User.Role.STUDENT,
        )
        other_profile = StudentProfile.objects.create(
            user=other_user, student_number="2026-0002", program=self.program,
        )
        other_enrollment = Enrollment.objects.create(
            student=other_profile, academic_year=self.year, semester=self.semester,
        )
        other_subject = Subject.objects.create(code="SECRET1", title="Private Record")
        other_section = self.make_section(other_subject, "OTHER", day=1, start=time(13), end=time(15))
        other_item = EnrollmentSubject.objects.create(enrollment=other_enrollment, section=other_section)
        Grade.objects.create(enrollment_subject=other_item, final_grade=Decimal("4.8"), status="Passed")
        own_item = EnrollmentSubject.objects.create(enrollment=self.enrollment, section=self.section)
        Grade.objects.create(enrollment_subject=own_item, final_grade=Decimal("4.2"), status="Passed")
        response = self.client.get(reverse("grades"), {"semester": self.semester.pk, "show": "1"})
        self.assertContains(response, "IT101")
        self.assertNotContains(response, "SECRET1")


class EnrollmentAndScheduleTests(PortalTestCase):
    def test_reject_registration_for_inactive_term(self):
        old_year = AcademicYear.objects.create(
            label="2025-2026", starts_on=date(2025, 8, 1), ends_on=date(2026, 5, 31)
        )
        old_term = Semester.objects.create(academic_year=old_year, term=Semester.Term.SECOND)
        old_section = Section.objects.create(
            code="OLD", subject=self.second_subject, academic_year=old_year, semester=old_term,
        )
        self.client.post(reverse("enrollment-add", args=[old_section.pk]))
        self.assertFalse(Enrollment.objects.filter(student=self.student, semester=old_term).exists())
        self.assertContains(self.client.get(reverse("enrollment")), "only available for the active semester")

    def test_evaluation_is_limited_to_current_assigned_class_and_cannot_duplicate(self):
        EnrollmentSubject.objects.create(enrollment=self.enrollment, section=self.section)
        payload = {
            "faculty": self.faculty.pk, "subject": self.subject.pk, "rating": 5,
            "teaching_clarity": 4, "preparedness": 5, "comments": "Clear and helpful.",
        }
        response = self.client.post(reverse("faculty-evaluation"), payload)
        self.assertRedirects(response, reverse("faculty-evaluation"))
        self.assertEqual(FacultyEvaluation.objects.count(), 1)
        response = self.client.post(reverse("faculty-evaluation"), payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(FacultyEvaluation.objects.count(), 1)

    def test_add_course_and_prevent_duplicate_subject(self):
        response = self.client.post(reverse("enrollment-add", args=[self.section.pk]))
        self.assertRedirects(response, reverse("enrollment"))
        self.assertEqual(self.enrollment.enrollment_subjects.count(), 1)
        another_section = self.make_section(self.subject, "A2", day=2)
        self.client.post(reverse("enrollment-add", args=[another_section.pk]))
        self.assertEqual(self.enrollment.enrollment_subjects.count(), 1)
        self.assertContains(self.client.get(reverse("enrollment")), "same subject twice")

    def test_reject_overlapping_schedule(self):
        EnrollmentSubject.objects.create(enrollment=self.enrollment, section=self.section)
        overlapping = self.make_section(self.second_subject, "OVERLAP", day=0, start=time(9), end=time(11))
        self.client.post(reverse("enrollment-add", args=[overlapping.pk]))
        self.assertEqual(self.enrollment.enrollment_subjects.count(), 1)
        self.assertContains(self.client.get(reverse("enrollment")), "conflicts with a registered class")

    def test_prerequisite_is_required_before_registration(self):
        Prerequisite.objects.create(subject=self.second_subject, prerequisite=self.subject)
        self.client.post(reverse("enrollment-add", args=[self.second_section.pk]))
        self.assertEqual(self.enrollment.enrollment_subjects.count(), 0)
        self.assertContains(self.client.get(reverse("enrollment")), "Prerequisites not yet completed")

    def test_prevent_registration_above_maximum_units(self):
        self.program.maximum_units = 3
        self.program.save()
        EnrollmentSubject.objects.create(enrollment=self.enrollment, section=self.section)
        self.client.post(reverse("enrollment-add", args=[self.second_section.pk]))
        self.assertEqual(self.enrollment.enrollment_subjects.count(), 1)
        self.assertContains(self.client.get(reverse("enrollment")), "exceed your maximum unit load")

    def test_reject_grade_updates_from_students(self):
        item = EnrollmentSubject.objects.create(enrollment=self.enrollment, section=self.section)
        response = self.client.post(reverse("grade-update", args=[item.pk]), {"midterm": "3.4", "final": "4.2"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Grade.objects.filter(enrollment_subject=item).exists())

    def test_faculty_cannot_edit_grades_even_for_assigned_sections(self):
        item = EnrollmentSubject.objects.create(enrollment=self.enrollment, section=self.section)
        self.client.force_login(self.other_faculty)
        response = self.client.post(reverse("grade-update", args=[item.pk]), {"midterm": "3.4", "final": "4.2"})
        self.assertEqual(response.status_code, 403)
        self.client.force_login(self.faculty)
        response = self.client.post(reverse("grade-update", args=[item.pk]), {"midterm": "3.4", "final": "3.1"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Grade.objects.exists())
        self.assertNotContains(self.client.get(reverse("faculty-classes")), "Manage grade")

    def test_schedule_page_flags_conflicting_registered_classes(self):
        EnrollmentSubject.objects.create(enrollment=self.enrollment, section=self.section)
        overlapping = self.make_section(self.second_subject, "CONFLICT", day=0, start=time(9), end=time(11))
        EnrollmentSubject.objects.create(enrollment=self.enrollment, section=overlapping)
        response = self.client.get(reverse("schedule"))
        self.assertContains(response, "Schedule conflict detected")

    def test_assessment_requires_admin_to_post_payments(self):
        EnrollmentSubject.objects.create(enrollment=self.enrollment, section=self.section)
        response = self.client.post(reverse("enrollment-assess"), {"enrollment": self.enrollment.pk})
        self.assertRedirects(response, reverse("enrollment"))
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.status, Enrollment.Status.ASSESSED)
        response = self.client.post(reverse("enrollment-pay"), {"enrollment": self.enrollment.pk})
        self.assertEqual(response.status_code, 403)
        self.enrollment.refresh_from_db()
        self.assertFalse(self.enrollment.payment_completed)
        self.assertFalse(StudentLedger.objects.filter(student=self.student_user.student_profile).exists())

    def test_ledger_credit_filter_hides_debit_rows_and_preserves_balance(self):
        from .models import StudentLedger, Transaction

        ledger = StudentLedger.objects.create(
            student=self.student, academic_year=self.year, semester=self.semester,
        )
        Transaction.objects.create(
            ledger=ledger, transaction_date=date(2026, 8, 1), posted_date=date(2026, 8, 1),
            details="Tuition fees", reference_number="DEMO-DEBIT", debit=Decimal("1000.00"),
        )
        Transaction.objects.create(
            ledger=ledger, transaction_date=date(2026, 8, 2), posted_date=date(2026, 8, 2),
            details="Demo payment", reference_number="DEMO-CREDIT", credit=Decimal("250.00"),
        )
        response = self.client.get(reverse("account"), {"show_only": "credit"})
        self.assertNotContains(response, "DEMO-DEBIT")
        self.assertContains(response, "DEMO-CREDIT")
        self.assertContains(response, "₱750.00")
