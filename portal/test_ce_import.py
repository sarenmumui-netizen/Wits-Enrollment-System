from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse

from .models import Enrollment, EnrollmentSubject, Grade, StudentProfile, User
from .tests import PortalTestCase


class CivilEngineeringImportTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.program.code = "BSCE"
        self.program.maximum_units = 24
        self.program.save()
        self.student.year_level = 3
        self.student.section = "C3"
        self.student.save()
        self.subject.code = "IT201"
        self.subject.description = "Fictional demo curriculum subject: Data Structures."
        self.subject.save()
        self.section.code = "IT201-A"
        self.section.save()
        self.original = EnrollmentSubject.objects.create(enrollment=self.enrollment, section=self.section)

    def run_import(self):
        call_command("import_ce_subjects", student=self.student.student_number, stdout=StringIO())

    def test_repeat_import_preserves_admin_edits_and_other_students(self):
        other = StudentProfile.objects.create(
            user=User.objects.create_user(username="peer", email="peer@example.test"),
            program=self.program, student_number="DEMO-PEER",
        )
        other_term = Enrollment.objects.create(student=other, semester=self.semester, academic_year=self.year)
        peer_item = EnrollmentSubject.objects.create(enrollment=other_term, section=self.section)
        self.run_import()
        self.run_import()
        items = self.enrollment.enrollment_subjects
        self.assertEqual(items.count(), 8)
        self.assertEqual(self.enrollment.total_units, 24)
        self.assertFalse(Grade.objects.exists())
        self.assertEqual(list(other_term.enrollment_subjects.all()), [peer_item])
        for route in ("enrollment", "grades", "curriculum", "schedule"):
            response = self.client.get(reverse(route), {"show": 1})
            for number in range(301, 309):
                self.assertContains(response, f"CE{number}")
            self.assertNotContains(response, "IT201")
            self.assertNotContains(response, "Schedule conflict detected")
        first = items.get(subject__code="CE301")
        first.section.schedules.update(room="New room")
        Grade.objects.create(enrollment_subject=first, midterm=4)
        self.run_import()
        self.assertEqual(first.section.schedules.get().room, "New room")
        self.assertEqual(Grade.objects.get().midterm, 4)

    def test_import_refuses_graded_replacement(self):
        Grade.objects.create(enrollment_subject=self.original, final=3)
        with self.assertRaises(CommandError):
            self.run_import()
        self.assertEqual(Grade.objects.get().final, 3)
        self.assertEqual(list(self.enrollment.enrollment_subjects.all()), [self.original])

    def test_conflict_rolls_back_all_changes(self):
        self.second_subject.code = "CE308"
        self.second_subject.save()
        with self.assertRaises(CommandError):
            self.run_import()
        self.assertEqual(list(self.enrollment.enrollment_subjects.all()), [self.original])
        self.assertFalse(self.program.subject_set.exists())
