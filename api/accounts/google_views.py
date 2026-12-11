"""
Owner sign-in with Google (endpoints under /api/auth/google/) and the owner list
(/api/owner/google-emails/). The rules are in google.py and owner_access.py.

None of these endpoints holds branch data: the owner list is one list for the whole business,
so there is nothing to scope by branch.
"""
import logging

from django.conf import settings
from django.contrib.auth.models import update_last_login
from django.http import HttpResponseRedirect
from django.middleware.csrf import get_token
from rest_framework import exceptions, mixins, permissions, viewsets
from rest_framework.views import APIView

from common.drf import ResultViewSetMixin
from common.results import BaseResult, ErrorCode
from . import audit, google, owner_access
from .access import IsOwner
from .cookies import set_auth_cookies
from .models import OwnerGoogleEmail
from .serializers import OwnerGoogleEmailSerializer
from .tokens import build_tokens
from .views import LoginThrottle

logger = logging.getLogger(__name__)

APP_URL = '/'             # the client is served from the same address as the API
LOGIN_URL = '/login'
FAILED = 'failed'         # the sign-in did not complete (cancelled, expired, or a check failed)


def _not_configured():
    return BaseResult.failure(
        ErrorCode.NOT_CONFIGURED, 'Google sign-in is not set up on this server.',
    ).to_response()


class GoogleConfigView(APIView):
    """GET: {"enabled": true|false}. The login page shows the Google button only when enabled."""
    permission_classes = [permissions.AllowAny]  # asked before anyone is logged in
    authentication_classes = []

    def get(self, request):
        return BaseResult.ok({'enabled': google.get_config() is not None}).to_response()


class GoogleStartView(APIView):
    """GET (a normal page visit, not an API call): remember this attempt in a cookie, go to Google."""
    permission_classes = [permissions.AllowAny]  # this is a login step
    authentication_classes = []
    throttle_classes = [LoginThrottle]

    def get(self, request):
        config = google.get_config()
        if config is None:
            return _not_configured()
        flow = google.new_flow()
        response = HttpResponseRedirect(google.authorization_url(config, flow))
        response.set_cookie(
            google.FLOW_COOKIE, google.pack_flow(flow), max_age=google.FLOW_MAX_AGE,
            path=google.FLOW_COOKIE_PATH, secure=settings.AUTH_COOKIE['SECURE'], httponly=True, samesite='Lax',
        )
        return response


class GoogleCallbackView(APIView):
    """
    GET: where Google sends the browser back. On success the auth cookies are set and the
    browser goes to the app; otherwise to the login page with ?google=<reason>.
    """
    permission_classes = [permissions.AllowAny]  # this is a login step
    authentication_classes = []
    throttle_classes = [LoginThrottle]

    def get(self, request):
        config = google.get_config()
        if config is None:
            return _not_configured()

        flow = google.unpack_flow(request.COOKIES.get(google.FLOW_COOKIE))
        code = request.query_params.get('code', '')
        if flow is None or not code or not google.same(request.query_params.get('state', ''), flow.state):
            return self._finish(HttpResponseRedirect(f'{LOGIN_URL}?google={FAILED}'))

        try:
            id_token = google.exchange_code(config, code, flow.verifier)
            claims = google.verify_id_token(config, id_token, flow.nonce)
            user = owner_access.owner_for_sign_in(claims)
        except google.GoogleSignInError as exc:
            logger.warning('Google sign-in failed: %s', exc)
            return self._finish(HttpResponseRedirect(f'{LOGIN_URL}?google={FAILED}'))
        except owner_access.SignInRefused as refused:
            return self._finish(HttpResponseRedirect(f'{LOGIN_URL}?google={refused.code}'))

        refresh, access_token, _, _ = build_tokens(user)
        update_last_login(None, user)
        audit.record(user, audit.OWNER_SIGNED_IN, target=user.email)
        get_token(request)  # make sure the csrftoken cookie is set
        return self._finish(set_auth_cookies(HttpResponseRedirect(APP_URL), access_token, refresh))

    @staticmethod
    def _finish(response):
        """One attempt, one cookie: it is removed whatever the outcome."""
        response.delete_cookie(google.FLOW_COOKIE, path=google.FLOW_COOKIE_PATH, samesite='Lax')
        return response


class OwnerGoogleEmailViewSet(ResultViewSetMixin, mixins.ListModelMixin, mixins.CreateModelMixin,
                              mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """Owner access page: the Google accounts that may sign in as owner. Owners only."""
    serializer_class = OwnerGoogleEmailSerializer
    permission_classes = [IsOwner]

    def get_queryset(self):
        owner_access.ensure_seeded()
        return OwnerGoogleEmail.objects.select_related('added_by')

    def perform_create(self, serializer):
        serializer.instance = owner_access.add_email(self.request.user, serializer.validated_data['email'])

    def perform_destroy(self, instance):
        if instance.email == owner_access.normalize(self.request.user.email):
            raise exceptions.ValidationError(
                {'detail': "You can't remove the Google account you are signed in with."}, code='not_allowed')
        owner_access.remove_email(self.request.user, instance)
