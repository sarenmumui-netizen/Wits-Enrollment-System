"""Interactive maintenance of the restricted classroom administrator."""
from django.conf import settings
from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.models import Q

from portal.models import FacultyProfile, StudentProfile, User
from portal.private_input import hidden_input
from .create_classroom_account import prompt_password

LOGIN = "schooladmin"
EMAIL = "schooladmin@example.invalid"


def require_hosted_database():
    db = connection.settings_dict
    if (settings.DEBUG or connection.vendor != "postgresql"
            or not db["HOST"].endswith((".pooler.supabase.com", ".supabase.co"))
            or db["OPTIONS"].get("sslmode") not in {"require", "verify-ca", "verify-full"}):
        raise CommandError("Requires Supabase PostgreSQL with SSL and DEBUG=False. No changes made.")


def find_admin(lock=False):
    users = User.objects.filter(username__iexact=LOGIN)
    if lock:
        users = users.select_for_update()
    matches = list(users[:2])
    if len(matches) > 1 or (matches and matches[0].username != LOGIN):
        raise CommandError("Conflicting username. Review existing accounts before continuing.")
    return matches[0] if matches else None


def check_identity(user):
    if StudentProfile.objects.filter(student_number__iexact=LOGIN).exists():
        raise CommandError("Student identifier conflict. No changes made.")
    if user is None:
        if User.objects.filter(Q(email__iexact=EMAIL) | Q(username__iexact=EMAIL)).exists():
            raise CommandError("Reserved email already in use. No changes made.")
        return
    if (not (user.is_superuser or user.role == User.Role.ADMIN)
            or StudentProfile.objects.filter(user=user).exists()
            or FacultyProfile.objects.filter(user=user).exists()):
        raise CommandError("This identifier is not a dedicated administrator. Refusing to change it.")


class Command(BaseCommand):
    help = "Check, configure or verify schooladmin on the hosted classroom database."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["status", "setup", "verify"])

    def handle(self, action, **options):
        require_hosted_database()
        user = find_admin()
        if user:
            self.stdout.write(f"schooladmin exists. is_active={user.is_active} is_staff={user.is_staff} "
                              f"is_superuser={user.is_superuser} usable_password={user.has_usable_password()}")
        else:
            self.stdout.write("schooladmin is absent.")
        if action == "status":
            return
        check_identity(user)
        if action == "setup":
            confirmation = "RESET schooladmin" if user else "CREATE schooladmin"
            self.stdout.write("This grants full administrator access and sets a new password.")
            if input(f"Type {confirmation} to continue: ").strip() != confirmation:
                raise CommandError("Cancelled. No changes made.")
            candidate = User(username=LOGIN, email=user.email if user else EMAIL,
                             role=User.Role.ADMIN, is_active=True, is_staff=True, is_superuser=True)
            prompt_password(candidate, self.stdout)
            with transaction.atomic():
                if connection.vendor == "postgresql":
                    with connection.cursor() as cursor:
                        cursor.execute("SET LOCAL lock_timeout = '5s'")
                        cursor.execute("SET LOCAL statement_timeout = '30s'")
                current = find_admin(lock=True)
                if current != user or (current and current.password != user.password):
                    raise CommandError("Account changed during setup. Run admin-status again.")
                check_identity(current)
                if current is None:
                    candidate.save(force_insert=True)
                    user = candidate
                else:
                    fields = ("role", "is_active", "is_staff", "is_superuser", "password")
                    for field in fields:
                        setattr(current, field, getattr(candidate, field))
                    current.save(update_fields=fields)
                    user = current
            self.stdout.write("Administrator saved. Re-enter the new password to verify it.")
        if not user or not user.is_superuser:
            raise CommandError("No matching superuser. Run admin-setup.")
        password = hidden_input("Administrator password: ")
        # Exercise the actual Django Admin form without persisting hash upgrades or a session.
        with transaction.atomic():
            form = AdminAuthenticationForm(request=None, data={"username": LOGIN, "password": password})
            accepted = form.is_valid() and form.get_user().pk == user.pk
            transaction.set_rollback(True)
        if not accepted:
            raise CommandError("Admin authentication failed. Check the password and account flags.")
        self.stdout.write("Django Admin accepted the hosted credentials. Sign in at /admin/.")
