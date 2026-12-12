from django.conf import settings
from django.middleware.csrf import CsrfViewMiddleware
from rest_framework import exceptions
from rest_framework_simplejwt.authentication import JWTAuthentication

from .tokens import token_is_current


class _CSRFCheck(CsrfViewMiddleware):
    def _reject(self, request, reason):
        return reason


class CookieJWTAuthentication(JWTAuthentication):
    """
    Reads the access token from the HttpOnly cookie (falls back to the
    Authorization header). Because the browser sends cookies automatically,
    unsafe requests authenticated by cookie must also pass Django's CSRF check
    (the client sends the `csrftoken` cookie value in the X-CSRFToken header).
    """

    def authenticate(self, request):
        header = self.get_header(request)
        if header is not None:
            raw_token = self.get_raw_token(header)
            from_cookie = False
        else:
            raw_token = request.COOKIES.get(settings.AUTH_COOKIE['ACCESS_NAME'])
            from_cookie = True

        if raw_token is None:
            return None

        validated_token = self.get_validated_token(raw_token)
        user = self.get_user(validated_token)

        if from_cookie:
            self.enforce_csrf(request)

        return user, validated_token

    def get_user(self, validated_token):
        """The token's user, unless their sessions were ended after this token was made."""
        user = super().get_user(validated_token)
        if not token_is_current(validated_token, user):
            raise exceptions.AuthenticationFailed('This session was ended. Log in again.', code='session_ended')
        return user

    def enforce_csrf(self, request):
        check = _CSRFCheck(lambda req: None)
        check.process_request(request)
        reason = check.process_view(request, None, (), {})
        if reason:
            raise exceptions.PermissionDenied(f'CSRF Failed: {reason}')
