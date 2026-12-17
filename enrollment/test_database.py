from pathlib import Path
from secrets import token_urlsafe
from urllib.parse import quote

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from .database import database_config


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
        self.assertEqual(config["PASSWORD"], password)
        self.assertEqual(config["NAME"], "my db")
        self.assertEqual(config["PORT"], 6543)
        self.assertEqual(config["OPTIONS"]["sslmode"], "require")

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
