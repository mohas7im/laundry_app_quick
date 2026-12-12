import json
import os
import subprocess
import sys
from pathlib import Path

from django.conf import settings
from django.core import mail
from django.test import SimpleTestCase

from accounts.emails import send_verify_code


class EmailSettingsTests(SimpleTestCase):
    def load_default_mailer(self, host: str) -> dict:
        result = subprocess.run(
            [
                sys.executable, '-B', '-c',
                'import json; import django; from django.conf import settings; '
                'django.setup(); print(json.dumps(settings.MAILERS["default"]))',
            ],
            cwd=Path(__file__).resolve().parents[1],
            env={
                **os.environ,
                'DJANGO_SETTINGS_MODULE': 'config.settings',
                'DJANGO_SECRET_KEY': 'test-only-settings-key',
                'PYTHON_DOTENV_DISABLED': '1',
                'DATABASE_URL': '',
                'EMAIL_HOST': host,
                'EMAIL_PORT': '2525',
                'EMAIL_USE_TLS': 'False',
                'EMAIL_HOST_USER': 'test-smtp-user',
                'EMAIL_HOST_PASSWORD': 'test-smtp-password',
            },
            capture_output=True, text=True, timeout=30, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_settings_load_with_smtp_environment(self) -> None:
        self.assertEqual(self.load_default_mailer('smtp.example.com'), {
            'BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
            'OPTIONS': {
                'host': 'smtp.example.com',
                'port': 2525,
                'use_tls': False,
                'username': 'test-smtp-user',
                'password': 'test-smtp-password',
                'timeout': 15,
            },
        })

    def test_settings_use_console_without_smtp_host(self) -> None:
        self.assertEqual(self.load_default_mailer(''), {
            'BACKEND': 'django.core.mail.backends.console.EmailBackend',
        })

    def test_verification_email_uses_test_outbox(self) -> None:
        self.assertTrue(send_verify_code('123456', 'owner@example.com', 'Test Owner'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['owner@example.com'])
        self.assertEqual(mail.outbox[0].from_email, settings.DEFAULT_FROM_EMAIL)
        self.assertIn('123456', mail.outbox[0].body)
