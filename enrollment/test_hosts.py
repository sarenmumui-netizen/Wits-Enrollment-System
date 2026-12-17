import os
from pathlib import Path
from runpy import run_path
from secrets import token_urlsafe
from unittest.mock import patch

from django.core.exceptions import DisallowedHost, ImproperlyConfigured
from django.test import RequestFactory, SimpleTestCase


class HostSettingsTests(SimpleTestCase):
    def config(self, **variables):
        env = {"RENDER": "true", "DJANGO_SECRET_KEY": token_urlsafe(64),
               "RENDER_EXTERNAL_HOSTNAME": "classroom-example.onrender.com", **variables}
        with patch.dict(os.environ, env, clear=True), patch("enrollment.database.configured_database"):
            return run_path(str(Path(__file__).with_name("settings.py")), run_name="enrollment.host_test")

    def test_render_host_and_custom_domains(self):
        config = self.config(
            ALLOWED_HOSTS=" https://school.example.org/, school.example.org:443 ",
            DJANGO_ALLOWED_HOSTS="portal.example.org",
            CSRF_TRUSTED_ORIGINS="https://school.example.org/",
            DJANGO_CSRF_TRUSTED_ORIGINS="https://portal.example.org:8443",
        )
        self.assertEqual(config["ALLOWED_HOSTS"], [
            "school.example.org", "portal.example.org", "classroom-example.onrender.com",
        ])
        self.assertEqual(config["CSRF_TRUSTED_ORIGINS"], [
            "https://school.example.org", "https://portal.example.org:8443",
            "https://classroom-example.onrender.com",
        ])
        with self.settings(ALLOWED_HOSTS=config["ALLOWED_HOSTS"]):
            request = RequestFactory().get("/", HTTP_HOST="classroom-example.onrender.com")
            self.assertEqual(request.get_host(), "classroom-example.onrender.com")
            with self.assertRaises(DisallowedHost):
                RequestFactory().get("/", HTTP_HOST="unrelated.onrender.com").get_host()

    def test_debug_defaults_and_false(self):
        for flags in ({}, {"DEBUG": "False"}, {"DJANGO_DEBUG": " false "},
                      {"DJANGO_DEBUG": "1", "DEBUG": "False"}):
            self.assertFalse(self.config(**flags)["DEBUG"])
        self.assertTrue(self.config(DEBUG="True")["DEBUG"])

    def test_reject_wildcards(self):
        for value in ("*", ".onrender.com", "*.onrender.com"):
            with self.assertRaises(ImproperlyConfigured):
                self.config(ALLOWED_HOSTS=value)
