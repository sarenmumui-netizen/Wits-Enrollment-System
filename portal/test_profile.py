from datetime import date, timedelta
from io import BytesIO
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .models import AcademicYear, Enrollment, Program, Semester, StudentProfile, User


class ProfileTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        program = Program.objects.create(code="TEST", name="Example program")
        cls.user = User.objects.create_user("test-profile", "test@example.invalid")
        cls.student = StudentProfile.objects.create(
            student_number="P1", user=cls.user, program=program, curriculum_year="2018–2019",
        )
        year = AcademicYear.objects.create(label="2026–2027", starts_on=date(2026, 8, 1),
                                           ends_on=date(2027, 5, 30))
        term = Semester.objects.create(academic_year=year, term="1st", is_current=True)
        Enrollment.objects.create(student=cls.student, academic_year=year, semester=term,
                                  status=Enrollment.Status.OFFICIAL)

    def setUp(self):
        self.client.force_login(self.user)

    def test_sections_and_access(self):
        page = self.client.get(reverse("profile"))
        self.assertFalse(page.context["form"].is_bound)
        self.assertNotContains(page, "This field is required.")
        for label in ("Personal Information", "Family Information", "Academic Information",
                      "Other Information", "Example program", "First Semester", "2018–2019", "Enrolled"):
            self.assertContains(page, label)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("profile")).status_code, 302)
        faculty = User.objects.create_user("faculty-test", "faculty@example.invalid", role="faculty")
        self.client.force_login(faculty)
        self.assertEqual(self.client.get(reverse("profile")).status_code, 403)
        admin = User.objects.create_superuser("manager", "manager@example.invalid")
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse("admin:portal_studentprofile_change",
                                                   args=[self.student.pk])), "Curriculum year")

    def test_edit_and_protected_fields(self):
        data = dict(contact_number="123", same_address="on", address="Example Street", region="R",
                    province="P", municipality="M", telephone="555", current_region="Different",
                    suffix="Jr", no_suffix="on", birthdate="2005-12-18", father_name="Example",
                    emergency_contact="321", other_information="Note", student_number="P2",
                    contact_email="updated@example.invalid", year_level=4, curriculum_year="X")
        page = self.client.post(reverse("profile"), data, follow=True)
        self.assertContains(page, "Your profile changes were saved")
        s = self.student
        s.refresh_from_db()
        self.assertEqual((s.student_number, s.year_level, s.curriculum_year), ("P1", 1, "2018–2019"))
        self.assertEqual((s.suffix, s.father_name, s.emergency_contact, s.other_information),
                         ("", "Example", "321", "Note"))
        self.assertEqual(s.user.email, "test@example.invalid")
        self.assertEqual(s.contact_email, data["contact_email"])
        for key in s.address_fields:
            self.assertEqual(getattr(s, "current_" + key), data[key])
        with patch("portal.models.timezone.localdate", return_value=date(2026, 12, 17)):
            self.assertEqual(s.age, 20)
        with patch("portal.models.timezone.localdate", return_value=date(2026, 12, 18)):
            self.assertEqual(s.age, 21)
        data.pop("same_address")
        self.client.post(reverse("profile"), data)
        s.refresh_from_db()
        self.assertEqual(s.current_region, "Different")

    def test_invalid_input(self):
        page = self.client.post(reverse("profile"), {
            "birthdate": timezone.localdate() + timedelta(days=1),
            "photo": SimpleUploadedFile("x.png", b"invalid"), "contact_number": "555",
        })
        self.assertContains(page, "Birthdate cannot be in the future")
        self.assertContains(page, "Choose a valid JPEG")
        self.student.refresh_from_db()
        self.assertFalse(self.student.contact_number)

    def test_picture_is_private(self):
        photo = BytesIO()
        Image.new("RGB", (700, 800)).save(photo, "PNG")
        self.client.post(reverse("profile"), {"contact_number": "555",
                         "photo": SimpleUploadedFile("photo.png", photo.getvalue())})
        url = reverse("profile-picture")
        response = self.client.get(url)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(Image.open(BytesIO(response.content)).height, 480)
        other = User.objects.create_user("other-profile", "other@example.invalid")
        StudentProfile.objects.create(student_number="P2", user=other, program=self.student.program)
        self.client.force_login(other)
        self.assertEqual(self.client.get(url, {"student": self.student.pk}).status_code, 404)
        self.client.force_login(self.user)
        self.client.post(reverse("profile"), {"contact_number": "555", "remove_photo": "on"})
        self.assertEqual(self.client.get(url).status_code, 404)
