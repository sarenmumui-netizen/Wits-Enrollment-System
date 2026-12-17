from pathlib import Path
from secrets import token_urlsafe
from unittest.mock import patch
from urllib.parse import quote

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from .database import configured_database, database_config


class DatabaseConfigTests(SimpleTestCase):
    def test_local_fallback_only(self):
        self.assertEqual(database_config("", Path("."))["NAME"], Path("db.sqlite3"))
        with self.assertRaises(ImproperlyConfigured):
            database_config("", Path("."), on_render=True)

    def test_pooler(self):
        password = token_urlsafe() + "@:/?#%"
        url = f"postgres://role.test:{quote(password, safe='')}@test.pooler.supabase.com:6543/my%20db"
        config = database_config(url, Path("."))
        self.assertEqual(config["HOST"], "test.pooler.supabase.com")
        self.assertEqual(config["USER"], "role.test")
        self.assertTrue(config["PASSWORD"] == password)
        self.assertEqual(config["NAME"], "my db")
        self.assertEqual(config["PORT"], 6543)
        self.assertEqual(config["OPTIONS"]["sslmode"], "require")

    def test_render_pooler_and_safe_output(self):
        password = token_urlsafe() + "+%40@:/?#&="
        for port in (5432, 6543):
            env = {
                "RENDER": "true",
                "DATABASE_URL": f"postgresql://postgres.projectref:{quote(password, safe='')}"
                                f"@test.pooler.supabase.com:{port}/private_db?sslmode=require",
                "PGUSER": "other", "PGPASSWORD": token_urlsafe(), "PGPORT": "9999",
                "PGHOST": "other.invalid", "PGDATABASE": "other",
            }
            with patch("builtins.print") as output:
                config = configured_database(Path("."), env)
            self.assertTrue(config["PASSWORD"] == password)
            self.assertEqual(config["NAME"], "private_db")
            self.assertEqual(config["USER"], "postgres.projectref")
            self.assertEqual(config["OPTIONS"]["sslmode"], "require")
            diagnostic = output.call_args.args[0]
            self.assertTrue(diagnostic == (
                "engine=django.db.backends.postgresql hostname=test.pooler.supabase.com "
                f"port={port} username=postgres.projectref"
            ))

    def test_invalid_pooler_and_conflicts(self):
        url = f"postgresql://postgres.projectref:{token_urlsafe()}@test.pooler.supabase.com/db"
        for value in (url.replace("postgres.projectref", "postgres"), url + "?user=other",
                      "postgresql://postgres.projectref@test.pooler.supabase.com/db"):
            with self.assertRaises(ImproperlyConfigured):
                database_config(value, Path("."), on_render=True)
        for key in ("PGHOSTADDR", "PGSERVICE"):
            with self.assertRaises(ImproperlyConfigured):
                configured_database(Path("."), {"RENDER": "true", "DATABASE_URL": url, key: "other"})

    def test_direct_connection(self):
        url = "postgresql://role@db.example.supabase.co/postgres"
        config = database_config(url + "?sslmode=verify-full", Path("."))
        self.assertEqual(config["PORT"], 5432)
        self.assertEqual(config["OPTIONS"]["sslmode"], "verify-full")
        with self.assertRaises(ImproperlyConfigured):
            database_config(url + "?sslmode=disable", Path("."))

    def test_invalid_urls_do_not_disclose_secrets(self):
        secret = token_urlsafe()
        for host in ("host", "hostname", "example.invalid:bad"):
            with self.assertRaises(ImproperlyConfigured) as error:
                database_config(f"postgres://role:{secret}@{host}/db", Path("."))
            self.assertNotIn(secret, str(error.exception))
