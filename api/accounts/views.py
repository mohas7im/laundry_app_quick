from django.conf import settings
from django.contrib.auth.models import update_last_login
from django.db import transaction
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from rest_framework import exceptions, permissions, viewsets
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings as jwt_settings
from rest_framework_simplejwt.tokens import RefreshToken

from common.drf import ResultViewSetMixin
from common.results import BaseResult, ErrorCode
from . import audit, owner_access
from .access import IsOwner, get_access, menu_permission
from .cookies import clear_auth_cookies, set_auth_cookies
from .models import User
from .passwords import GOOGLE_ONLY_MESSAGE, is_google_only_owner, set_password_by_owner
from .serializers import (
    ChangePasswordSerializer,
    LoginSerializer,
    MeSerializer,
    OwnerSetPasswordSerializer,
    StaffUserSerializer,
    SwitchBranchSerializer,
    is_owner_user,
    other_active_owner_exists,
)
from .tokens import build_tokens, remember_of, revoke_all_sessions, token_is_current


def _auth_response(request, message, user, refresh, access_token, access, active):
    """data = current user (with active branch); cookies = the new token pair."""
    get_token(request)  # make sure the csrftoken cookie is set/rotated
    context = {'access': access, 'active_branch_id': active.branch.id if active else None}
    response = BaseResult.ok(MeSerializer(user, context=context).data, message).to_response()
    return set_auth_cookies(response, access_token, refresh)


def _token_branch_id(request):
    """active_branch_id claim of the request's access token (None if no token)."""
    token = getattr(request, 'auth', None)
    return token.get('active_branch_id') if token is not None else None


def _blacklist_cookie_refresh(request):
    raw = request.COOKIES.get(settings.AUTH_COOKIE['REFRESH_NAME'])
    if raw:
        try:
            RefreshToken(raw).blacklist()
        except TokenError:
            pass


class LoginThrottle(AnonRateThrottle):
    scope = 'login'


class CsrfView(APIView):
    """GET once on app start so the browser has a `csrftoken` cookie."""
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        return BaseResult.ok({'csrf_token': get_token(request)}, 'CSRF cookie set.').to_response()


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [LoginThrottle]

    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']

        tokens = build_tokens(user, serializer.validated_data.get('branch_id'),
                              remember=serializer.validated_data['remember_me'])
        update_last_login(None, user)
        return _auth_response(request, 'Logged in successfully.', user, *tokens)


class RefreshView(APIView):
    """
    Rotate the refresh token and re-issue the access token with claims recomputed
    from the RBAC tables, so role/permission/branch changes apply within 15 minutes.
    """
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request):
        raw = request.COOKIES.get(settings.AUTH_COOKIE['REFRESH_NAME'])
        if not raw:
            return BaseResult.failure(ErrorCode.NOT_AUTHENTICATED, 'Refresh token missing.').to_response()

        try:
            old = RefreshToken(raw)  # verifies signature, expiry and blacklist
        except TokenError:
            return self._reject()

        user = User.objects.filter(pk=old.get(jwt_settings.USER_ID_CLAIM), is_active=True).first()
        if user is None or not token_is_current(old, user):  # switched off, or sessions ended since
            return self._reject()

        old.blacklist()
        refresh, access_token, _, active = build_tokens(user, old.get('active_branch_id'), remember=remember_of(old))
        get_token(request)
        data = {'active_branch_id': str(active.branch.id) if active else None}
        response = BaseResult.ok(data, 'Token refreshed.').to_response()
        return set_auth_cookies(response, access_token, refresh)

    @staticmethod
    def _reject():
        response = BaseResult.failure(ErrorCode.NOT_AUTHENTICATED, 'Refresh token invalid or expired.').to_response()
        return clear_auth_cookies(response)


class SwitchBranchView(APIView):
    """Issue a new token pair scoped to another branch the user can access."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = SwitchBranchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        branch_id = serializer.validated_data['branch_id']

        if get_access(request.user).branch(branch_id) is None:
            return BaseResult.failure(ErrorCode.PERMISSION_DENIED, 'You do not have access to this branch.').to_response()

        _blacklist_cookie_refresh(request)
        tokens = build_tokens(request.user, branch_id, remember=remember_of(request.auth))
        return _auth_response(request, 'Branch switched.', request.user, *tokens)


class LogoutView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request):
        _blacklist_cookie_refresh(request)
        response = BaseResult.ok(message='Logged out.').to_response()
        return clear_auth_cookies(response)


class MeView(APIView):
    """The logged-in user, their roles/permissions, branches, and the active one (from the token)."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        context = {'active_branch_id': _token_branch_id(request)}
        return BaseResult.ok(MeSerializer(request.user, context=context).data, 'User retrieved successfully.').to_response()


class ChangePasswordView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)

        request.user.set_password(serializer.validated_data['new_password'])
        request.user.save(update_fields=['password'])

        # Log out other devices, then issue a fresh pair for this session (same branch).
        revoke_all_sessions(request.user)
        refresh, access_token, _, _ = build_tokens(request.user, _token_branch_id(request), remember=remember_of(request.auth))
        response = BaseResult.ok(message='Password changed.').to_response()
        return set_auth_cookies(response, access_token, refresh)


class StaffUserViewSet(ResultViewSetMixin, viewsets.ModelViewSet):
    """Users menu: view/create/edit/delete accounts. Only owners may change an owner's account."""
    serializer_class = StaffUserSerializer
    permission_classes = [menu_permission('users')]
    search_fields = ['full_name', 'username', 'email', 'phone']

    def get_queryset(self):
        return User.objects.prefetch_related('user_roles__role', 'user_roles__branch')

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if not hasattr(self.request, '_access'):
            self.request._access = get_access(self.request.user)
        context['actor_is_owner'] = self.request._access.is_owner
        return context

    def _guard_owner_target(self, target):
        if is_owner_user(target) and not self.request._access.is_owner:
            raise exceptions.PermissionDenied('Only an owner can change an owner account.')

    @staticmethod
    def _snapshot(user):
        roles = sorted((str(ur.role_id), str(ur.branch_id or '')) for ur in user.user_roles.all())
        return {'username': user.username, 'email': user.email, 'full_name': user.full_name, 'phone': user.phone,
                'is_active': user.is_active, 'roles': roles}

    def perform_create(self, serializer):
        user = serializer.save()
        audit.record(self.request.user, audit.USER_UPDATED, target=user.audit_name, detail='User created.')

    def perform_update(self, serializer):
        # one transaction, target row locked: the permission checks below read the same row they then change
        with transaction.atomic():
            locked = User.objects.select_for_update().get(pk=serializer.instance.pk)
            self._guard_owner_target(locked)
            before = self._snapshot(self.get_queryset().get(pk=locked.pk))
            if ('username' in serializer.validated_data and serializer.validated_data['username'] != before['username']
                    and not self.request._access.is_owner):
                raise exceptions.PermissionDenied('Only an owner can change a username.')
            was_active = before['is_active']
            user = serializer.save()
            user = self.get_queryset().get(pk=user.pk)  # fresh roles
            after = self._snapshot(user)
            changed = [k for k in after if after[k] != before[k]]
            # a new username or new roles: the old sessions no longer describe this user
            if (was_active and not user.is_active) or serializer.validated_data.get('password') or {'username', 'roles'} & set(changed):
                revoke_all_sessions(user)
            if changed:
                names = {'full_name': 'name', 'is_active': 'active', 'roles': 'roles/branches'}
                audit.record(self.request.user, audit.USER_UPDATED, target=before['username'] or before['email'] or user.audit_name,
                             detail='Changed: ' + ', '.join(names.get(k, k) for k in changed) + '.')
            if serializer.validated_data.get('password'):
                audit.record(self.request.user, audit.USER_PASSWORD_SET, target=user.audit_name,
                             detail='Set on the Users form. Sessions ended.')
    def perform_destroy(self, instance):
        if instance.pk == self.request.user.pk:
            raise exceptions.ValidationError({'detail': "You can't delete your own account."}, code='not_allowed')
        self._guard_owner_target(instance)
        if is_owner_user(instance) and not other_active_owner_exists(instance):
            raise exceptions.ValidationError(
                {'detail': 'This is the only active owner. Add another owner first.'}, code='not_allowed')
        with transaction.atomic():
            revoke_all_sessions(instance)
            owner_access.revoke_entries_of_deleted_user(self.request.user, instance)
            instance.delete()


class OwnerSetPasswordView(APIView):
    """
    POST /api/owner/users/<id>/set-password/ {"new_password": "..."}: the owner sets or resets
    any user's password (rules: accounts/passwords.py). The answer never contains the password.
    Users are not branch data (one list for the whole business), so there is nothing to scope.
    """
    permission_classes = [IsOwner]

    def post(self, request, user_id):
        target = get_object_or_404(User, pk=user_id)
        if is_google_only_owner(target):
            return BaseResult.failure(ErrorCode.OPERATION_NOT_ALLOWED, GOOGLE_ONLY_MESSAGE).to_response()
        serializer = OwnerSetPasswordSerializer(data=request.data, context={'target': target})
        serializer.is_valid(raise_exception=True)
        set_password_by_owner(request.user, target, serializer.validated_data['new_password'])

        response = BaseResult.ok(message=f'Password set. {target.full_name} must log in again.').to_response()
        if target.pk == request.user.pk:
            # the owner's own password: other devices are logged out, this one gets a fresh pair
            refresh, access_token, _, _ = build_tokens(target, _token_branch_id(request), remember=remember_of(request.auth))
            response = set_auth_cookies(response, access_token, refresh)
        return response
