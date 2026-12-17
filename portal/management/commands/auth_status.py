from collections import Counter

from django.conf import settings
from django.contrib.auth.hashers import check_password, identify_hasher
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from portal.models import User


class Command(BaseCommand):
    help = "Read-only login readiness check. Reports counts without account identifiers or password values."

    def add_arguments(self, parser):
        parser.add_argument("--verify", choices=["student", "admin"],
                            help="Verify a fictional classroom password without creating a session.")

    def handle(self, **options):
        self.stdout.write(f"Database engine: {connection.vendor}")
        executor = MigrationExecutor(connection)
        pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
        self.stdout.write(f"Pending migrations: {len(pending)}")
        if pending:
            raise CommandError("Review manage.py showmigrations --plan before checking accounts.")
        self.stdout.write(f"DEBUG: {settings.DEBUG}; secure session cookie: {settings.SESSION_COOKIE_SECURE}; "
                          f"secure CSRF cookie: {settings.CSRF_COOKIE_SECURE}")
        self.stdout.write("Authentication backends: " + ", ".join(settings.AUTHENTICATION_BACKENDS))

        counts = Counter()
        users = User.objects.values_list(
            "is_active", "is_staff", "is_superuser", "role", "student_profile__use_sample_records", "password"
        )
        # Avoid a server-side cursor when running through a transaction pooler.
        for active, staff, superuser, role, sample, encoded in users:
            counts["accounts"] += 1
            if not active:
                counts["inactive"] += 1
                continue
            if not User(password=encoded).has_usable_password():
                counts["disabled"] += 1
                continue
            try:
                hasher = identify_hasher(encoded)
                hasher.decode(encoded)
            except (ValueError, TypeError, KeyError, IndexError, AssertionError):
                counts["unknown"] += 1
                continue
            counts["recognized"] += 1
            if staff and (superuser or role == User.Role.ADMIN):
                counts["admins"] += 1
            if role == User.Role.STUDENT and sample is not None:
                counts["students"] += 1
                if sample:
                    counts["sample"] += 1
        for key, label in (
            ("accounts", "Total accounts"), ("inactive", "Inactive accounts"),
            ("disabled", "Active accounts with disabled passwords"),
            ("unknown", "Unrecognized or malformed password formats"),
            ("recognized", "Active accounts with recognized password hashes"),
            ("students", "Student login candidates with profiles"),
            ("sample", "Sample student login candidates"), ("admins", "Administrator login candidates"),
        ):
            self.stdout.write(f"{label}: {counts[key]}")

        classroom = User.objects.filter(username="CLASS-DEMO-01", email="class-demo-01@example.invalid",
                                        role=User.Role.STUDENT, student_profile__use_sample_records=True).first()
        administrator = User.objects.filter(username="classroom-admin", email="classroom-admin@example.invalid",
                                            is_staff=True, is_superuser=True).first()
        for label, account in (("student", classroom), ("administrator", administrator)):
            state = "absent"
            if account:
                state = "inactive" if not account.is_active else (
                    "password set" if account.has_usable_password() else "password disabled"
                )
            self.stdout.write(f"Fictional {label}: {state}")
        if classroom:
            profile = classroom.student_profile
            self.stdout.write(f"Sample enrollments: {profile.portal_enrollments.count()}; "
                              f"sample ledgers: {profile.portal_ledgers.count()}")

        if options["verify"]:
            from portal.management.commands.create_classroom_account import hidden_input

            admin = options["verify"] == "admin"
            username = "classroom-admin" if admin else "CLASS-DEMO-01"
            accounts = User.objects.filter(username=username, is_active=True,
                                           email=f"{username.lower()}@example.invalid")
            if admin:
                accounts = accounts.filter(is_staff=True, is_superuser=True)
            else:
                accounts = accounts.filter(role=User.Role.STUDENT, student_profile__use_sample_records=True)
            encoded = accounts.values_list("password", flat=True).first()
            if not encoded:
                raise CommandError("No active matching classroom account.")
            # No setter: verification cannot upgrade or rewrite the stored hash.
            if not check_password(hidden_input("Classroom password: "), encoded):
                raise CommandError("Password did not verify.")
            self.stdout.write("Classroom password verified.")
