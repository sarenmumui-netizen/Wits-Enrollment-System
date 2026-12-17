from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from portal.models import Program, StudentProfile, User
from portal.private_input import hidden_input
from .seed_ce_sample import populate_sample


def prompt_password(user, output):
    output.write("Input is hidden. Press Enter after each password, or Ctrl+C to cancel.")
    output.flush()
    password = hidden_input("New password: ")
    output.write("First entry received. Enter the same password again.")
    output.flush()
    confirmation = hidden_input("Confirm password: ")
    output.write("Confirmation received. Checking both entries...")
    output.flush()
    if not password or password != confirmation:
        raise CommandError("Passwords are empty or do not match.")
    try:
        validate_password(password, user)
    except ValidationError as error:
        raise CommandError(" ".join(error.messages)) from None
    output.write("Password confirmed. Hashing securely...")
    output.flush()
    user.set_password(password)


class Command(BaseCommand):
    help = "Create one fictional student or classroom superuser interactively. Never replaces an account."
    requires_migrations_checks = True

    def add_arguments(self, parser):
        parser.add_argument("kind", choices=["student", "admin"])

        parser.add_argument("--fill-empty", action="store_true",
                            help="Populate only a previously created empty fictional student.")

    def handle(self, kind, fill_empty=False, **options):
        admin = kind == "admin"
        username = "classroom-admin" if admin else "CLASS-DEMO-01"
        email = f"{username.lower()}@example.invalid"
        if fill_empty:
            if admin:
                raise CommandError("--fill-empty only applies to the classroom student.")
            with transaction.atomic():
                student = StudentProfile.objects.select_for_update().filter(
                    user__username=username, user__email=email, user__is_staff=False,
                    user__is_superuser=False, user__role=User.Role.STUDENT, student_number=username,
                    program__code="BSCE", use_sample_records=True,
                ).first()
                if not student or student.enrollments.exists() or student.ledgers.exists():
                    raise CommandError("No empty classroom student found. Nothing changed.")
                student.year_level, student.section, student.admission_status = 3, "C3", "Old"
                student.save(update_fields=["year_level", "section", "admission_status"])
                populate_sample(student)
            self.stdout.write("Created fictional records. Existing credentials preserved.")
            return
        if (User.objects.filter(Q(username__iexact=username) | Q(email__iexact=email)
                                | Q(email__iexact=username) | Q(username__iexact=email)).exists()
                or StudentProfile.objects.filter(student_number__iexact=username).exists()):
            raise CommandError("Classroom identifier already in use. No account changed.")
        user = User(username=username, email=email, first_name="Casey" if admin else "Alex",
                    last_name="Example", role=User.Role.ADMIN if admin else User.Role.STUDENT,
                    is_staff=admin, is_superuser=admin)
        prompt_password(user, self.stdout)
        with transaction.atomic():
            user.save(force_insert=True)
            if not admin:
                program, _ = Program.objects.get_or_create(
                    code="BSCE", defaults={"name": "Bachelor of Science in Civil Engineering"},
                )
                student = StudentProfile.objects.create(
                    user=user, student_number=username, program=program,
                    year_level=3, section="C3", admission_status="Old",
                )
                populate_sample(student)
        self.stdout.write(self.style.SUCCESS(f"Created {kind} login: {username}"))
