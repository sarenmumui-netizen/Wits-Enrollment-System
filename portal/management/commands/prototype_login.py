from django.conf import settings
from django.contrib.auth.hashers import identify_hasher
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.models import Q

from portal.forms import LoginForm
from portal.models import EnrollmentSubject, Grade, Program, StudentProfile, User
from .create_classroom_account import hidden_input, prompt_password
from .seed_ce_sample import PROTOTYPE_LOGIN, populate_sample

PREVIOUS = "CLASS-DEMO-01"
DEMO_EMAIL = "class-demo-01@example.invalid"


def lookup(identifier):
    # Check every namespace accepted by LoginForm, not just the username.
    matches = User.objects.filter(
        Q(username__iexact=identifier) | Q(email__iexact=identifier)
        | Q(student_profile__student_number__iexact=identifier)
    )
    if matches.count() > 1:
        raise CommandError("Ambiguous login identifier. Resolve the conflict in Django Admin.")
    return matches.first()


def is_sample(user, identifier):
    profile = getattr(user, "student_profile", None)
    return bool(profile and user.username == identifier and profile.student_number == identifier
                and user.role == User.Role.STUDENT and not user.is_staff and not user.is_superuser
                and profile.use_sample_records and profile.program.code == "BSCE")


def eligible_for_setup(user, identifier):
    if not is_sample(user, identifier) or user.email != DEMO_EMAIL or not user.is_active:
        return False
    profile = user.student_profile
    return not (profile.enrollments.filter(is_sample=False).exists()
                or profile.ledgers.filter(is_sample=False).exists())


def sample_counts(student):
    assignments = EnrollmentSubject.objects.filter(enrollment__in=student.portal_enrollments)
    return (
        student.portal_enrollments.count(),
        assignments.count(),
        Grade.objects.filter(enrollment_subject__in=assignments).count(),
        student.portal_ledgers.filter(transactions__credit__gt=0).distinct().count(),
    )


class Command(BaseCommand):
    help = "Inspect, provision or verify the authorized classroom student login."
    requires_migrations_checks = True

    def progress(self, message):
        self.stdout.write(message)
        self.stdout.flush()

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["status", "setup", "verify"])
        parser.add_argument("--reuse-demo", action="store_true",
                            help="Rename the earlier fictional CLASS-DEMO-01 student instead of duplicating it.")

    def handle(self, action, reuse_demo=False, **options):
        self.stdout.write(f"Database: {connection.vendor}; DEBUG: {settings.DEBUG}")
        user = lookup(PROTOTYPE_LOGIN)
        if action == "status":
            if not user:
                self.stdout.write("Requested login absent.")
                if lookup(PREVIOUS):
                    self.stdout.write("Earlier demo identifier present. Check eligibility before reuse.")
                return
            if not is_sample(user, PROTOTYPE_LOGIN):
                raise CommandError("Identifier in use outside the expected sample profile. No changes made.")
            password = "disabled"
            if user.has_usable_password():
                try:
                    password = identify_hasher(user.password).algorithm
                except ValueError:
                    password = "unrecognized"
            student = user.student_profile
            self.stdout.write(f"Requested login present; active: {user.is_active}; password format: {password}")
            terms, subjects, grades, payments = sample_counts(student)
            self.stdout.write(f"Sample semesters: {terms}; subjects: {subjects}; grade records: {grades}; "
                              f"ledgers with payments: {payments}")
            return

        if action == "verify":
            if not is_sample(user, PROTOTYPE_LOGIN):
                raise CommandError("Expected classroom account not found.")
            form = LoginForm({"identifier": PROTOTYPE_LOGIN, "password": hidden_input("Password: ")})
            # The backend may upgrade an old hash; verification must remain read-only.
            with transaction.atomic():
                valid = form.is_valid() and form.user.pk == user.pk
                transaction.set_rollback(True)
            if not valid:
                raise CommandError("Login rejected. Check active status and password.")
            self.stdout.write("Login form and authentication backend accepted the password.")
            return

        if settings.DEBUG:
            raise CommandError("Disable DEBUG before provisioning.")
        previous = lookup(PREVIOUS)
        if user and not reuse_demo and is_sample(user, PROTOTYPE_LOGIN):
            self.progress("Sample login already exists. Profile, password and records left unchanged.")
            return
        if user and previous:
            raise CommandError("Both identifiers exist. Review in Django Admin; no accounts merged.")
        if previous and not reuse_demo:
            raise CommandError("Earlier classroom login exists. Use --reuse-demo to explicitly rename it.")
        if reuse_demo and not previous:
            raise CommandError("No earlier demo login to reuse.")
        existing = user or previous
        if existing:
            identifier = PREVIOUS if previous else PROTOTYPE_LOGIN
            if not eligible_for_setup(existing, identifier):
                raise CommandError("Refusing to modify an unverified, inactive or non-sample account.")
        elif lookup(DEMO_EMAIL):
            raise CommandError("The reserved fictional email is already in use.")

        candidate = User(username=PROTOTYPE_LOGIN, email=DEMO_EMAIL, first_name="Alex",
                         last_name="Example", role=User.Role.STUDENT)
        prompt_password(candidate, self.stdout)
        self.progress("Hash complete. Starting the classroom database transaction...")
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL lock_timeout = '5s'")
                    cursor.execute("SET LOCAL statement_timeout = '30s'")
            if existing:
                locked = User.objects.select_for_update().get(pk=existing.pk)
                student = StudentProfile.objects.select_for_update().get(user=locked)
                if not eligible_for_setup(locked, identifier) or locked.password != existing.password:
                    raise CommandError("Account changed during setup. Run status again.")
                locked.username = PROTOTYPE_LOGIN
                locked.password = candidate.password
                locked.save(update_fields=["username", "password"])
                student.student_number = PROTOTYPE_LOGIN
                student.save(update_fields=["student_number"])
            else:
                candidate.save(force_insert=True)
                program, _ = Program.objects.get_or_create(
                    code="BSCE", defaults={"name": "Bachelor of Science in Civil Engineering"},
                )
                student = StudentProfile.objects.create(
                    user=candidate, student_number=PROTOTYPE_LOGIN, program=program,
                )
            if not student.enrollments.exists() and not student.ledgers.exists():
                student.year_level, student.section, student.admission_status = 3, "C3", "Old"
                student.save(update_fields=["year_level", "section", "admission_status"])
                populate_sample(student, progress=self.progress)
            self.progress("Checking sample grades and ledgers before commit...")
            if sample_counts(student) != (5, 45, 45, 5):
                raise CommandError("Incomplete sample history. No credentials or records changed.")
        self.progress("Classroom login saved. Database transaction committed.")
