"""
Steps that use an emailed 6-digit code (rules and storage: accounts/codes.py):

- owner email verification: GET /api/auth/owner-email/, POST .../send-code/, POST .../verify/
  (the owner, logged in; this is how an owner with an incomplete profile completes it)
- forgot password: POST /api/auth/forgot-password/ and /api/auth/forgot-password/confirm/
  (anyone, logged out; the code goes to the OWNER's verified email, so the boss approves every reset)
"""
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework import permissions, serializers
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError

from common.results import BaseResult, ErrorCode
from . import audit, codes, emails, owner_access
from .access import IsOwnerRole
from .models import EmailCode, User
from .serializers import (
    ForgotPasswordSerializer,
    MeSerializer,
    OwnerEmailSendSerializer,
    OwnerEmailVerifySerializer,
    ResetPasswordSerializer,
    find_login_user,
)
from .tokens import revoke_all_sessions
from .views import _token_branch_id

FORGOT_ANSWER = 'If the account exists, a code was sent to the owner.'
BAD_CODE = 'This code is not valid or has expired. Ask for a new one.'


class _IpThrottle(SimpleRateThrottle):
    """One counter per IP address, whoever is (or is not) logged in."""

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class CodeRequestThrottle(_IpThrottle):
    scope = 'code_request'


class CodeTryThrottle(_IpThrottle):
    scope = 'code_try'


class ForgotPasswordView(APIView):
    """
    Ask for a reset code. The answer is always the same, whether the account exists or not.
    Nothing is sent for: an unknown or switched-off account, a Google-only owner (no password),
    5 codes already this hour for the account, or no owner email to send to.
    """
    permission_classes = [permissions.AllowAny]  # a login step: the user cannot log in
    authentication_classes = []
    throttle_classes = [CodeRequestThrottle]

    def post(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = find_login_user(serializer.validated_data['username'])
        if user and user.is_active and not user.google_only and not codes.send_limit_reached(user, EmailCode.RESET_PASSWORD):
            recipients = codes.reset_recipients(user)
            if recipients:
                code = codes.issue(user, EmailCode.RESET_PASSWORD, ', '.join(recipients))
                sent = emails.send_reset_code(code, recipients, user.audit_name, user.full_name)
                detail = 'Code sent to the owner.' if sent else 'Code could not be sent.'
            else:
                detail = 'no_owner_inbox'
            audit.record(None, audit.PASSWORD_RESET_REQUESTED, target=user.audit_name, detail=detail)
        return BaseResult.ok(message=FORGOT_ANSWER).to_response()


class ResetPasswordView(APIView):
    """Code from the owner + a new password (the usual password rules). Ends every session of the account."""
    permission_classes = [permissions.AllowAny]  # a login step: the user cannot log in
    authentication_classes = []
    throttle_classes = [CodeTryThrottle]

    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = find_login_user(data['username'])

        # the same checks and wording whether or not the account exists
        try:
            validate_password(data['new_password'], user or User(email=data['username'].strip().lower()))
        except DjangoValidationError as e:
            raise serializers.ValidationError({'new_password': list(e.messages)})

        usable = user is not None and user.is_active and not user.google_only
        if not usable or codes.check(user, EmailCode.RESET_PASSWORD, data['code']) is None:
            raise serializers.ValidationError({'code': BAD_CODE})

        with transaction.atomic():
            user.set_password(data['new_password'])
            user.save(update_fields=['password'])
            revoke_all_sessions(user)  # token version up + refresh tokens blacklisted: every device logs in again
            audit.record(user, audit.PASSWORD_RESET_DONE, target=user.audit_name,
                         detail='Reset with a code sent to the owner. Sessions ended.')
        return BaseResult.ok(message='Password changed. Log in with your new password.').to_response()


class OwnerEmailView(APIView):
    """The owner's email status, and the address to pre-fill (first of OWNER_GOOGLE_EMAILS, from the server)."""
    permission_classes = [IsOwnerRole]  # an owner whose profile is incomplete must reach this
    throttle_classes = []

    def get(self, request):
        user = request.user
        data = {
            'verified_email': user.verified_email,
            'email_verified_at': user.email_verified_at,
            'suggested_email': settings.OWNER_GOOGLE_EMAILS[0] if settings.OWNER_GOOGLE_EMAILS else '',
        }
        return BaseResult.ok(data).to_response()


class OwnerEmailSendCodeView(APIView):
    permission_classes = [IsOwnerRole]
    throttle_classes = [CodeRequestThrottle]

    def post(self, request):
        serializer = OwnerEmailSendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email']
        if codes.send_limit_reached(request.user, EmailCode.VERIFY_EMAIL):
            return BaseResult.failure(ErrorCode.TOO_MANY_REQUESTS,
                                      'Too many codes were sent. Wait an hour and try again.').to_response(status=429)
        code = codes.issue(request.user, EmailCode.VERIFY_EMAIL, email)
        if not emails.send_verify_code(code, email, request.user.full_name):
            return BaseResult.failure(ErrorCode.OPERATION_NOT_ALLOWED,
                                      'The email could not be sent. Try again later, or ask IT.').to_response()
        audit.record(request.user, audit.OWNER_EMAIL_CODE_SENT, target=request.user.audit_name)
        return BaseResult.ok(message=f'A code was sent to {email}.').to_response()


class OwnerEmailVerifyView(APIView):
    permission_classes = [IsOwnerRole]
    throttle_classes = [CodeTryThrottle]

    def post(self, request):
        serializer = OwnerEmailVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        owner_access.ensure_seeded()
        user = request.user
        with transaction.atomic():
            row = codes.check(user, EmailCode.VERIFY_EMAIL, serializer.validated_data['code'])
            if row is not None:
                if not owner_access.link_verified_email(user, row.email):
                    return BaseResult.failure(
                        ErrorCode.OPERATION_NOT_ALLOWED,
                        'This email is already linked to another account. Use a different address or contact IT.',
                    ).to_response(status=409)
                user.verified_email = row.email
                user.email_verified_at = timezone.now()
                user.save(update_fields=['verified_email', 'email_verified_at'])
                audit.record(user, audit.OWNER_EMAIL_VERIFIED, target=user.audit_name, detail='Verified with a code.')
        if row is None:
            raise serializers.ValidationError({'code': BAD_CODE})
        context = {'active_branch_id': _token_branch_id(request)}
        return BaseResult.ok(MeSerializer(user, context=context).data, 'Email verified.').to_response()
