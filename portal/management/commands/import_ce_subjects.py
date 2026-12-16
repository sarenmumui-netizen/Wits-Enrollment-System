from datetime import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from portal.models import ClassSchedule, Enrollment, EnrollmentSubject, Section, Semester, Subject, User


# Fictional meetings: weekday (Monday = 0), start hour, room.
COURSES = (
    ("CE301", "Structural Theory", 0, 10, "CE-301"),
    ("CE302", "Hydraulics", 0, 14, "CE-302"),
    ("CE303", "Geotechnical Engineering", 1, 13, "CE-303"),
    ("CE304", "Construction Materials and Testing", 2, 10, "CE-304"),
    ("CE305", "Transportation Engineering", 3, 8, "CE-305"),
    ("CE306", "Engineering Management", 4, 8, "CE-306"),
    ("CE307", "Reinforced Concrete Design", 4, 13, "CE-307"),
    ("CE308", "Quantity Surveying", 5, 8, "CE-308"),
)


class Command(BaseCommand):
    help = "Import eight fictional BSCE C3 courses into one local first-semester enrollment."

    def add_arguments(self, parser):
        parser.add_argument("--student", required=True, help="Demo student number")
        parser.add_argument("--year", type=int, default=2026, help="Starting academic year")

    @transaction.atomic
    def handle(self, *args, **options):
        if connection.vendor != "sqlite":
            raise CommandError("Only the local SQLite demo database is supported.")
        year = options["year"]
        try:
            enrollment = Enrollment.objects.select_related("student__program", "semester").get(
                student__student_number=options["student"], student__user__role=User.Role.STUDENT,
                student__program__code="BSCE", student__year_level=3, student__section="C3",
                academic_year__starts_on__year=year, academic_year__ends_on__year=year + 1,
                semester__term=Semester.Term.FIRST,
            )
        except (Enrollment.DoesNotExist, Enrollment.MultipleObjectsReturned):
            raise CommandError("Expected one third-year BSCE C3 enrollment for that student and year.")
        program = enrollment.student.program
        if program.maximum_units != 24:
            raise CommandError("Expected a 24-unit program. Shared program limits were not changed.")

        codes = {course[0] for course in COURSES}
        assignments = enrollment.enrollment_subjects.all()
        for item in assignments.exclude(subject__code__in=codes).select_related("subject", "section"):
            if (item.subject.code != "IT201" or item.section.code != "IT201-A"
                    or not item.subject.description.startswith("Fictional demo curriculum subject:")
                    or hasattr(item, "grade")):
                raise CommandError(f"Cannot replace existing registration {item.subject.code}.")
            item.delete()

        faculty = User.objects.filter(role=User.Role.FACULTY,
                                      email="marco.reyes@faculty-demo.example.test").first()
        for code, title, day, start, room in COURSES:
            subject, _ = Subject.objects.get_or_create(code=code, defaults={
                "program": program, "title": title, "year_level": 3,
                "semester": Semester.Term.FIRST, "lecture_units": 3, "laboratory_units": 0,
            })
            if subject.program_id != program.pk or subject.total_units != 3:
                raise CommandError(f"{code} conflicts with the existing catalog.")
            section, created = Section.objects.get_or_create(
                semester=enrollment.semester, subject=subject, code="C3",
                defaults={"academic_year": enrollment.academic_year, "faculty": faculty,
                          "cluster": "C3", "remarks": "Unofficial sample course"},
            )
            if created:
                ClassSchedule.objects.create(section=section, day=day, starts_at=time(start),
                                             ends_at=time(start + 3), room=room)
            item, _ = EnrollmentSubject.objects.get_or_create(
                enrollment=enrollment, subject=subject, defaults={"section": section},
            )
            if item.section_id != section.pk:
                raise CommandError(f"{code} is already assigned in another section.")
        self.stdout.write(self.style.SUCCESS(
            f"Unofficial BSCE demo: {assignments.count()} courses, {enrollment.total_units} units."
        ))
