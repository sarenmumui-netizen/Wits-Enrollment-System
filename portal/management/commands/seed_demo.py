from datetime import date, time
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from portal.models import (
    AcademicYear, Announcement, ClassSchedule, Enrollment, EnrollmentSubject,
    FacultyProfile, Notification, Prerequisite, Program, Section,
    Semester, StudentLedger, StudentProfile, Subject, Transaction, User,
)


class Command(BaseCommand):
    help = "Create fictional educational prototype student, faculty, and admin demo records."

    @transaction.atomic
    def handle(self, *args, **options):
        program, _ = Program.objects.update_or_create(
            code="BSIT", defaults={"name": "Bachelor of Science in Information Technology", "maximum_units": 24}
        )
        current_year, _ = AcademicYear.objects.update_or_create(
            label="2026–2027",
            defaults={"starts_on": date(2026, 8, 1), "ends_on": date(2027, 5, 31), "is_current": True},
        )
        past_year, _ = AcademicYear.objects.update_or_create(
            label="2025–2026",
            defaults={"starts_on": date(2025, 8, 1), "ends_on": date(2026, 5, 31), "is_current": False},
        )
        current_term, _ = Semester.objects.update_or_create(
            academic_year=current_year, term=Semester.Term.FIRST,
            defaults={"starts_on": date(2026, 8, 10), "ends_on": date(2026, 12, 20), "is_current": True},
        )
        past_term, _ = Semester.objects.update_or_create(
            academic_year=past_year, term=Semester.Term.SECOND,
            defaults={"starts_on": date(2026, 1, 5), "ends_on": date(2026, 5, 30), "is_current": False},
        )

        student_user = self._user("julia.santos", "julia.santos@student-demo.example.test", "Julia", "Santos", User.Role.STUDENT)
        faculty_user = self._user("marco.reyes", "marco.reyes@faculty-demo.example.test", "Marco", "Reyes", User.Role.FACULTY)
        admin_user = self._user("portal.admin", "portal.admin@admin-demo.example.test", "Casey", "Administrator", User.Role.ADMIN, staff=True)
        student, _ = StudentProfile.objects.update_or_create(
            user=student_user,
            defaults={
                "student_number": "2026-0018", "program": program, "year_level": 2, "section": "B",
                "admission_status": "Regular", "contact_number": "+63 917 555 0180",
                "address": "18 Sample Lane, Demo City", "guardian_name": "Alex Santos",
                "guardian_contact": "+63 917 555 0120",
            },
        )
        FacultyProfile.objects.update_or_create(
            user=faculty_user, defaults={"faculty_number": "FAC-014", "department": "Computing Studies"}
        )

        subjects = {}
        subject_data = [
            ("IT101", "Introduction to Computing", Decimal("3"), Decimal("0"), 1, "1st"),
            ("IT102", "Programming Fundamentals", Decimal("3"), Decimal("1"), 1, "2nd"),
            ("MTH101", "College Algebra", Decimal("3"), Decimal("0"), 1, "1st"),
            ("ENG101", "Academic Writing", Decimal("3"), Decimal("0"), 1, "1st"),
            ("IT201", "Data Structures", Decimal("3"), Decimal("1"), 2, "1st"),
            ("IT202", "Database Systems", Decimal("3"), Decimal("0"), 2, "1st"),
            ("HUM201", "Ethics in Technology", Decimal("3"), Decimal("0"), 2, "1st"),
            ("IT203", "Web Application Development", Decimal("3"), Decimal("1"), 2, "1st"),
        ]
        for code, title, lecture, lab, year_level, term in subject_data:
            subjects[code], _ = Subject.objects.update_or_create(
                code=code,
                defaults={
                    "title": title, "description": f"Fictional demo curriculum subject: {title}.",
                    "lecture_units": lecture, "laboratory_units": lab,
                    "year_level": year_level, "semester": term,
                },
            )
        prerequisite_pairs = [
            ("IT102", "IT101"), ("IT201", "IT102"), ("IT202", "IT102"), ("IT203", "IT102")
        ]
        for subject_code, prerequisite_code in prerequisite_pairs:
            Prerequisite.objects.get_or_create(subject=subjects[subject_code], prerequisite=subjects[prerequisite_code])

        past_sections = {}
        for code in ("IT101", "IT102", "MTH101"):
            section, _ = Section.objects.update_or_create(
                code=f"{code}-P1", subject=subjects[code], semester=past_term,
                defaults={"academic_year": past_year, "cluster": "A", "faculty": faculty_user, "capacity": 40},
            )
            past_sections[code] = section

        current_sections = {}
        for code, section_code, cluster, day, starts, ends, room in [
            ("IT201", "IT201-A", "A", 0, time(8, 0), time(10, 0), "C-204"),
            ("IT202", "IT202-A", "A", 1, time(10, 0), time(12, 0), "C-210"),
            ("HUM201", "HUM201-B", "B", 2, time(13, 0), time(15, 0), "H-108"),
            ("IT203", "IT203-B", "B", 3, time(15, 0), time(17, 0), "LAB-3"),
        ]:
            section, _ = Section.objects.update_or_create(
                code=section_code, subject=subjects[code], semester=current_term,
                defaults={
                    "academic_year": current_year, "cluster": cluster, "capacity": 35,
                    "faculty": faculty_user, "mode_of_delivery": "Face-to-face",
                    "remarks": "Bring student ID",
                },
            )
            current_sections[code] = section
            ClassSchedule.objects.update_or_create(
                section=section, day=day, starts_at=starts,
                defaults={"ends_at": ends, "room": room, "session_type": "Laboratory" if code in ("IT201", "IT203") else "Lecture"},
            )
        ClassSchedule.objects.update_or_create(
            section=current_sections["IT201"], day=2, starts_at=time(8, 0),
            defaults={"ends_at": time(10, 0), "room": "C-204", "session_type": "Lecture"},
        )

        past_enrollment, _ = Enrollment.objects.update_or_create(
            student=student, semester=past_term,
            defaults={"academic_year": past_year, "status": Enrollment.Status.OFFICIAL, "payment_completed": True},
        )
        for code in ("IT101", "IT102", "MTH101"):
            EnrollmentSubject.objects.get_or_create(enrollment=past_enrollment, section=past_sections[code])
        current_enrollment, _ = Enrollment.objects.update_or_create(
            student=student, semester=current_term,
            defaults={"academic_year": current_year, "status": Enrollment.Status.DRAFT},
        )
        EnrollmentSubject.objects.get_or_create(
            enrollment=current_enrollment, section=current_sections["IT201"]
        )
        ledger, _ = StudentLedger.objects.get_or_create(student=student, semester=current_term, defaults={"academic_year": current_year})
        for ref, details, debit, credit, day in [
            ("DEMO-2601-TU", "Tuition fees", "5000.00", "0.00", date(2026, 8, 11)),
            ("DEMO-2601-MI", "Miscellaneous fees", "850.00", "0.00", date(2026, 8, 11)),
            ("DEMO-2601-LB", "Laboratory fees", "700.00", "0.00", date(2026, 8, 11)),
            ("DEMO-2601-DS", "Demo merit discount", "0.00", "250.00", date(2026, 8, 12)),
            ("DEMO-2601-PM", "Demo payment credit", "0.00", "3000.00", date(2026, 8, 15)),
        ]:
            Transaction.objects.update_or_create(
                ledger=ledger, reference_number=ref,
                defaults={
                    "transaction_date": day, "posted_date": day, "details": details,
                    "debit": Decimal(debit), "credit": Decimal(credit), "processed_by": "Demo Cashier",
                },
            )
        announcements = [
            ("First semester enrollment window", "Self-enrollment is open for eligible students through the end of the demo registration period.", "Enrollment"),
            ("Grade posting schedule", "Administrator grade updates appear in your portal after submission. Contact your instructor for questions.", "Academic"),
            ("Classroom update", "Always review your plotted schedule for room changes before attending class.", "Schedule"),
        ]
        for title, body, category in announcements:
            announcement, _ = Announcement.objects.get_or_create(title=title, defaults={"body": body, "category": category})
            Notification.objects.get_or_create(
                user=student_user, announcement=announcement,
                defaults={"title": title, "body": body},
            )
        self.stdout.write(self.style.SUCCESS(
            "Demo data ready. Set local passwords with manage.py changepassword."
        ))

    @staticmethod
    def _user(username, email, first_name, last_name, role, staff=False):
        user, created = User.objects.get_or_create(
            username=username,
            defaults={
                "email": email, "first_name": first_name, "last_name": last_name,
                "role": role, "is_staff": staff, "is_superuser": staff,
            },
        )
        if created:
            user.set_unusable_password()
            user.save(update_fields=["password"])
        return user
