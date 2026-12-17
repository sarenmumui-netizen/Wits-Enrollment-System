"""Private, interactive Supabase setup. Run from PowerShell using the project Python."""
import argparse
import os
import re
import sys
from pathlib import Path
from secrets import token_urlsafe

import django
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command, CommandError
from django.db import connection, DatabaseError
from django.db.migrations.executor import MigrationExecutor

from enrollment.database import database_config
from portal.private_input import hidden_input


def check_target(url):
    config = database_config(url, Path.cwd(), on_render=True)
    host = config["HOST"]
    if not re.fullmatch(r"(?:[a-z0-9-]+\.)+pooler\.supabase\.com|db\.[a-z0-9-]+\.supabase\.co", host):
        raise CommandError("Use your classroom Supabase PostgreSQL URI, preferably the session pooler.")
    if config["PORT"] not in (5432, 6543):
        raise CommandError("Unexpected Supabase port.")
    return config


def run(action):
    print("Private input is hidden. Press Enter to submit or Ctrl+C to cancel.", flush=True)
    url = hidden_input("Classroom Supabase DATABASE_URL (hidden): ").strip()
    target = check_target(url)
    # These changes live only in this Python process. Never read local SQLite or .env files.
    for key in list(os.environ):
        if key.startswith("PG"):
            os.environ.pop(key)
    os.environ.update(DJANGO_SETTINGS_MODULE="enrollment.settings", DJANGO_DEBUG="False",
                      DJANGO_SECRET_KEY=token_urlsafe(64), DATABASE_URL=url, RENDER="false")
    django.setup()
    os.environ.pop("DATABASE_URL", None)
    if connection.vendor != "postgresql" or connection.settings_dict["HOST"] != target["HOST"]:
        raise CommandError("Expected the selected PostgreSQL connection. Stopping.")
    connection.settings_dict["OPTIONS"].update(
        connect_timeout=10, keepalives=1, keepalives_idle=20, keepalives_interval=5,
    )
    print("Connecting to Supabase and checking migrations...", flush=True)
    executor = MigrationExecutor(connection)
    if executor.migration_plan(executor.loader.graph.leaf_nodes()):
        raise CommandError("Pending migrations on the selected database. No changes made.")
    if action.startswith("admin-"):
        call_command("hosted_admin", action.removeprefix("admin-"))
        return
    call_command("prototype_login", "status")
    if action == "status":
        return
    if action == "setup":
        from portal.management.commands.prototype_login import PREVIOUS, PROTOTYPE_LOGIN, lookup

        current = lookup(PROTOTYPE_LOGIN)
        previous = lookup(PREVIOUS)
        if current and previous:
            raise CommandError("Conflicting identifiers; no changes made.")
        if current:
            print("Account already exists. No changes made. Run verify to check the password.", flush=True)
            return
        operation = (
                     "rename CLASS-DEMO-01 and reset its password" if previous else
                     "create a fictional student and sample records")
        if input(f"Type YES to {operation} for {PROTOTYPE_LOGIN}: ").strip() != "YES":
            raise CommandError("Cancelled. No changes made.")
        print("Starting setup. Nothing is saved until all sample checks pass.", flush=True)
        call_command("prototype_login", "setup", reuse_demo=bool(previous))
        print("Setup saved. Checking the hosted account...", flush=True)
        call_command("prototype_login", "status")
    print("Verification only. Enter the classroom password to test login.", flush=True)
    call_command("prototype_login", "verify")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["status", "setup", "verify",
                                           "admin-status", "admin-setup", "admin-verify"])
    try:
        run(parser.parse_args().action)
    except (CommandError, ImproperlyConfigured) as error:
        sys.exit(str(error))
    except (EOFError, KeyboardInterrupt):
        sys.exit("Cancelled. Run status before retrying if setup had already started.")
    except DatabaseError:
        sys.exit("PostgreSQL operation failed. Check the project, URI, permissions and migrations. Run status before retrying.")
    except Exception:
        sys.exit("Setup stopped. Connection details suppressed. Run status before retrying.")
    finally:
        if settings.configured:
            connection.close()
