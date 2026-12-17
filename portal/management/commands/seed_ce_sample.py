from datetime import date, timedelta
from decimal import Decimal
from random import SystemRandom

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from portal.sample_ledger_v1 import FEES, STAFF, STAGES, payment_description
from portal.models import (
    AcademicYear, Enrollment, EnrollmentSubject, Grade, Section,
    Semester, StudentLedger, StudentProfile, Subject, Transaction, User,
)

PROTOTYPE_LOGIN = "22-3361-845"
rng = SystemRandom()
COURSES = """CE131 2 Civil Engineering Orientation
CHEM131 3 Chemistry for Engineers (Lec)
CHEM181 1 Chemistry for Engineers (Lab)
MATH031 3 Mathematics in the Modern World
MATH137 3 Engineering Calculus 1
SOCSCI031 3 Readings in Philippine History
STS031 3 Science, Technology and Society
PE103 2 Movement Enhancement
NSTP111 3 National Service Training Program 1

ES081 1 Engineering Drawing
ES084 1 Computer Programming 1
MATH138 3 Engineering Calculus 2
NSTP112 3 National Service Training Program 2
PE104 2 Fitness Exercises
PHILO031 3 Ethics
PHYS132 3 Physics for Engineers (Lec)
PHYS182 1 Physics for Engineers (Lab)
PSYCH031 3 Understanding the Self
SOCSCI032 3 The Contemporary World

CE231 3 Statics of Rigid Bodies
CE261 3 Fundamentals of Surveying 1
ES031 3 Engineering Data Analysis
ES083 1 Computer Aided Design and Drafting
ES085 1 Computer Programming 2
HUM031 3 Art Appreciation
MATH237 3 Differential Equations
ENGL031 3 Purposive Communication
PE205 2 PATHFit 3

CE232 2 Dynamics of Rigid Bodies
CE234 5 Mechanics of Deformable Bodies
CE262 3 Fundamentals of Surveying 2
CE264 3 Construction Materials and Testing
ES032 3 Engineering Economics
ES034 3 Engineering Management
GEOL131A 2 Geology for Civil Engineers
PE206 2 PATHFit 4
GE-CE1 3 Technical Writing (ENGL014)

CE331 3 Highway and Railroad Engineering
CE333 3 Engineering Utilities 1
CE335 3 Engineering Utilities 2
CE337 1 Construction Safety Management
CE351 3 Numerical Solutions for CE Problems
CE361 5 Structural Theory
GE-CE2 3 Creative Thinking Tools (SSP031)
GE-CE3 3 Sustainable Development and Global Citizenship (SSP032)"""

TEACHERS = {
    "CE": "Mira Soliven", "CHEM": "Theo Aranda", "MATH": "Nina Velora",
    "PE": "Cal Tavera", "NSTP": "Jules Merino", "ES": "Enzo Delmar",
    "PHYS": "Lea Soriano", "GEOL": "Rico Alvero", "SOCSCI": "Ari Ventura",
    "HUM": "Pia Marisol", "ENGL": "Luz Valera",
}


def sample_user(username, name, role):
    existing = User.objects.filter(username=username).first()
    if existing:
        if (existing.role != role or existing.email != f"{username.lower()}@example.invalid"
                or existing.is_staff or existing.has_usable_password()):
            raise CommandError("Sample faculty identifier is already in use.")
        return existing
    first, last = name.split()
    return User.objects.create_user(
        username=username, email=f"{username.lower()}@example.invalid",
        first_name=first, last_name=last, role=role,
    )


def create_ledger(student, semester, start):
    ledger = StudentLedger.objects.create(
        student=student, is_sample=True, semester=semester, academic_year=semester.academic_year,
    )

    def post(day, category, details, staff, **amount):
        Transaction.objects.create(
            ledger=ledger, transaction_date=day, posted_date=day + timedelta(days=rng.randrange(2)),
            category=category, details=details, processed_by=staff, **amount,
        )

    for category, details, amount in FEES:
        post(start, category, details, STAFF[0], debit=amount)
    for i in range(len(STAGES)):
        amount = Decimal("14199.23" if i == 3 else "14199.22")
        part = Decimal(rng.randint(300000, 1100000)) / 100
        day = start + timedelta(days=30 * i + rng.randint(4, 16))
        post(day, *payment_description(i, 1), credit=part)
        post(day + timedelta(days=rng.randint(2, 9)), *payment_description(i, 2), credit=amount - part)
    if ledger.balance != 0:
        raise CommandError("Unbalanced sample ledger")


class Command(BaseCommand):
    help = "Seed sample records once for the existing local BSCE prototype login."

    @transaction.atomic
    def handle(self, **options):
        student = StudentProfile.objects.select_for_update().filter(
            student_number=PROTOTYPE_LOGIN, user__username=PROTOTYPE_LOGIN,
            user__role=User.Role.STUDENT, program__code="BSCE",
        ).first()
        if not student:
            raise CommandError("The existing BSCE prototype account is required.")
        if student.use_sample_records:
            self.stdout.write("Existing sample records preserved.")
            return
        populate_sample(student)
        self.stdout.write("Created prototype sample records.")


@transaction.atomic
def populate_sample(student, *, progress=None):
    """Generate records for a provisioned profile without reading another student's data."""
    if student.enrollments.filter(is_sample=True).exists() or student.ledgers.filter(is_sample=True).exists():
        raise CommandError("Sample records already exist. Nothing changed.")
    program = student.program
    faculty = {}
    for index, block in enumerate(COURSES.split("\n\n")):
        if progress:
            progress(f"Preparing fictional semester {index + 1} of 5...")
        level = index // 2 + 1
        year = 2023 + level
        second = index % 2
        label = f"{year}–{year + 1}"
        ay = AcademicYear.objects.filter(label__in=[label, label.replace("–", "-")]).first()
        if not ay:
            ay = AcademicYear.objects.create(
                label=label, starts_on=date(year, 8, 1), ends_on=date(year + 1, 5, 31),
                is_current=index == 4 and not AcademicYear.objects.filter(is_current=True).exists(),
            )
        start = date(year + 1, 1, 5) if second else date(year, 8, 10)
        term, _ = Semester.objects.get_or_create(
            academic_year=ay, term="2nd" if second else "1st",
            defaults=dict(starts_on=start, ends_on=start + timedelta(days=132),
                          is_current=index == 4 and not Semester.objects.filter(is_current=True).exists()),
        )
        enrollment = Enrollment.objects.create(
            student=student, is_sample=True, academic_year=ay, semester=term, status=Enrollment.Status.OFFICIAL,
            payment_completed=True, year_level=level,
        )
        for line in block.splitlines():
            code, units, title = line.split(" ", 2)
            prefix = next((p for p in TEACHERS if code.startswith(p)), "HUM")
            if prefix not in faculty:
                faculty[prefix] = sample_user(f"sample-ce-{prefix}", TEACHERS[prefix], User.Role.FACULTY)
            lab = int("(Lab)" in title)
            subject, _ = Subject.objects.get_or_create(code=code, defaults=dict(
                program=program, title=title, description=title, lecture_units=int(units)-lab,
                laboratory_units=lab, year_level=level, semester=term.term,
                equivalent_code=title.split("(")[1][:-1] if code.startswith("GE-") else "",
            ))
            if (subject.program_id != program.pk or subject.total_units != int(units)
                    or (subject.description or subject.title) != title):
                raise CommandError(f"Existing catalog conflict for {code}")
            section, _ = Section.objects.get_or_create(
                code=f"C{level}", subject=subject, semester=term,
                defaults=dict(academic_year=ay, faculty=faculty[prefix], remarks="Sample section"),
            )
            if section.remarks != "Sample section" or section.faculty_id != faculty[prefix].pk:
                raise CommandError(f"Existing section conflict for {code}")
            item = EnrollmentSubject.objects.create(enrollment=enrollment, section=section)
            mid, final = rng.sample(range(60, 101), 2)
            Grade.objects.create(
                enrollment_subject=item, professor=section.faculty, midterm=Decimal(mid)/20,
                final=Decimal(final)/20, final_grade=(Decimal(mid + final) / 40).quantize(Decimal("0.01")),
            )
        create_ledger(student, term, term.starts_on or start)
    student.use_sample_records = True
    student.curriculum_year = student.curriculum_year or "2018–2019"
    student.save(update_fields=["use_sample_records", "curriculum_year"])
