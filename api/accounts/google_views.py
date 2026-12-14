"""
Owner sign-in with Google (endpoints under /api/auth/google/) and the owner list
(/api/owner/google-emails/). The rules are in google.py and owner_access.py.

None of these endpoints holds branch data: the owner list is one list for the whole business,
so there is nothing to scope by branch.
"""
import logging

from django.conf import settings
from django.contrib.auth.models import update_last_login
from django.db import transaction
from django.http import HttpResponseRedirect
from django.middleware.csrf import get_token
from django.utils import timezone
from rest_framework import exceptions, mixins, permissions, viewsets
from rest_framework.views import APIView

from common.drf import ResultViewSetMixin
from common.results import BaseResult, ErrorCode
from . import audit, google, owner_access
from .access import IsOwner, has_verified_email
from .cookies import set_auth_cookies
from .models import OwnerGoogleEmail
from .serializers import OwnerGoogleEmailSerializer
from .tokens import build_tokens
from .views import LoginThrottle

logger = logging.getLogger(__name__)

APP_URL = '/'             # the client is served from the same address as the API
LOGIN_URL = '/login'
FAILED = 'failed'         # the sign-in did not complete (cancelled, expired, or a check failed)
REFUSAL_DETAIL = {        # audit text for the refusals decided in owner_access.py
    owner_access.UNVERIFIED: 'Google has not verified this email.',
    owner_access.NOT_ALLOWED: 'Not on the owner list.',
    owner_access.ACCOUNT: 'The account with this email is not an active owner.',
    owner_access.OTHER_GOOGLE: 'A different Google account than the one tied to this email.',
    owner_access.NOT_AUTHORITATIVE: 'First sign-in: Google cannot vouch for this address (not Gmail, no matching hosted domain).',
}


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
        if flow is None:
            return self._refuse(FAILED, detail='No sign-in was started in this browser, or it took too long.')
        if not google.same(request.query_params.get('state', ''), flow.state):
            return self._refuse(FAILED, detail='The state sent back did not match.')
        if not code:
            return self._refuse(FAILED, detail='Google sent no code (cancelled or refused at Google).')

        try:
            id_token = google.exchange_code(config, code, flow.verifier)
            claims = google.verify_id_token(config, id_token, flow.nonce)
            owner_access.ensure_seeded()  # on its own: a refused sign-in below must not undo the first-use copy
            # one transaction: the owner-list row stays locked until the tokens exist, so taking
            # the email off the list at the same moment waits, then ends this very session
            with transaction.atomic():
                user = owner_access.owner_for_sign_in(claims)
                refresh, access_token, _, _ = build_tokens(user)
                if not has_verified_email(user):  # Google vouched for this address: no code needed
                    user.verified_email = owner_access.normalize(claims['email'])
                    user.email_verified_at = timezone.now()
                    user.save(update_fields=['verified_email', 'email_verified_at'])
                update_last_login(None, user)
                audit.record(user, audit.OWNER_SIGNED_IN, target=user.audit_name)
        except google.GoogleSignInError as exc:
            logger.warning('Google sign-in failed: %s', exc)
            return self._refuse(FAILED, detail=str(exc))  # our own fixed wording, never a code or token
        except owner_access.SignInRefused as refused:
            return self._refuse(refused.code, email=refused.email)

        get_token(request)  # make sure the csrftoken cookie is set
        return self._finish(set_auth_cookies(HttpResponseRedirect(APP_URL), access_token, refresh))

    def _refuse(self, reason, email='', detail=''):
        """Back to the login page with the reason; every refusal is one audit row (never a code or token)."""
        audit.record(None, audit.OWNER_SIGN_IN_REFUSED, target=email, detail=detail or REFUSAL_DETAIL[reason])
        return self._finish(HttpResponseRedirect(f'{LOGIN_URL}?google={reason}'))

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

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)  # permission check first: owners only from here
        owner_access.ensure_seeded()               # before list, add and remove alike

    def get_queryset(self):
        return OwnerGoogleEmail.objects.select_related('added_by')

    def perform_create(self, serializer):
        try:
            serializer.instance = owner_access.add_email(self.request.user, serializer.validated_data['email'])
        except owner_access.DuplicateEmail:  # added by someone else between the check and the save
            raise exceptions.ValidationError({'email': 'This email is already on the list.'}, code='unique') from None

    def perform_destroy(self, instance):
        if instance.is_for(self.request.user):
            raise exceptions.ValidationError(
                {'detail': "You can't remove the Google account you are signed in with."}, code='not_allowed')
        owner_access.remove_email(self.request.user, instance)
