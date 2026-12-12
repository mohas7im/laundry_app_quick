"""
The emails this app sends. Short and plain, signed "Comfort Plus Laundry", no customer data.
The default mailer uses SMTP when the EMAIL_HOST environment variable is set
(docs/runbooks/email.md). Development falls back to the console, and tests use the outbox.
"""
import logging

from django.conf import settings
from django.core.mail import send_mail

logger = logging.getLogger(__name__)

MINUTES = 10


def _send(subject: str, body: str, recipients: list[str]) -> bool:
    """True if handed to the mail server. A failure is logged (no code in the log) and returns False."""
    if not recipients:
        logger.warning('No recipient for "%s": no owner email is set up.', subject)
        return False
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, recipients, fail_silently=False)
    except Exception:  # SMTP down, refused, bad settings: the caller shows a neutral answer anyway
        logger.exception('Sending "%s" failed.', subject)
        return False
    return True


def send_verify_code(code: str, to: str, owner_name: str) -> bool:
    body = (
        f'Comfort Plus Laundry\n\n'
        f'Hello {owner_name},\n\n'
        f'Your email verification code is: {code}\n\n'
        f'It works once and expires in {MINUTES} minutes. '
        f'If you did not ask for it, ignore this email.\n'
    )
    return _send('Comfort Plus Laundry: verify your email', body, [to])


def send_reset_code(code: str, recipients: list[str], account_email: str, account_name: str) -> bool:
    body = (
        f'Comfort Plus Laundry\n\n'
        f'A password reset was requested for this account:\n'
        f'  {account_name} ({account_email})\n\n'
        f'The reset code is: {code}\n\n'
        f'Give it to that person only if you approve the reset. It works once and expires in {MINUTES} minutes. '
        f'If this is not expected, ignore this email: nothing changes.\n'
    )
    return _send('Comfort Plus Laundry: password reset code', body, recipients)
