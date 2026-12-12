from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers

from branches.models import Branch, UserBranchAssignment
from roles.models import OWNER_ROLE, Role, UserRole
from .access import get_access, has_verified_email
from .models import USERNAME_RE, OwnerGoogleEmail, User, can_sign_in, clean_username, has_listed_entry
from .pins import PIN_RE, hash_pin, user_with_pin


# ── Current user (/auth/me, login response) ────────────────────────────────

class MeSerializer(serializers.ModelSerializer):
    """
    Context: 'access' (from get_access) and 'active_branch_id' (from the token).
    `roles`/`permissions` are organization-wide; each branch lists what applies there.
    """
    is_owner = serializers.SerializerMethodField()
    roles = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()
    active_branch_id = serializers.SerializerMethodField()
    branches = serializers.SerializerMethodField()
    # False for an owner who has not verified their email yet: owner pages stay closed (accounts/access.py)
    profile_complete = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'full_name', 'phone', 'is_owner', 'roles', 'permissions',
                  'active_branch_id', 'branches', 'profile_complete', 'verified_email', 'date_joined', 'last_login']
        read_only_fields = fields

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['username'] = data['username'] or ''
        data['email'] = data['email'] or ''
        return data

    def get_profile_complete(self, user):
        return has_verified_email(user) or not self._access(user).is_owner

    def _access(self, user):
        if 'access' not in self.context:
            self.context['access'] = get_access(user)
        return self.context['access']

    def get_is_owner(self, user):
        return self._access(user).is_owner

    def get_roles(self, user):
        return sorted({r.name for r in self._access(user).org_roles})

    def get_permissions(self, user):
        return sorted(self._access(user).org_permissions)

    def get_active_branch_id(self, user):
        value = self.context.get('active_branch_id')
        return str(value) if value else None

    def get_branches(self, user):
        return [
            {
                'id': str(b.branch.id),
                'name': b.branch.name,
                'code': b.branch.code,
                'roles': sorted(({'id': str(r.id), 'name': r.name} for r in {r.id: r for r in b.roles}.values()),
                                key=lambda r: r['name']),
                'permissions': sorted(b.permissions),
            }
            for b in self._access(user).branches
        ]


def find_login_user(identifier: str):
    """
    The user a login name stands for, or None.
    - a username (any case): the account with that username;
    - an email (it has an "@"): the account with that email, so existing email logins keep working.
    """
    value = (identifier or '').strip().lower()
    if not value or len(value) > 254:
        return None
    if '@' in value:
        return User.objects.filter(email__iexact=value).first()
    return User.objects.filter(username__iexact=value).first()

class LoginSerializer(serializers.Serializer):
    # Email or username. `email` is the older name of the same field and still accepted.
    username = serializers.CharField(required=False, max_length=254)
    email = serializers.CharField(required=False, max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    # "Stay signed in": ticked = 30-day refresh token kept by the browser, not ticked = 12 h, dropped on close
    # Optional. Absent (the previous web app's login) = a persistent session, as before.
    remember_me = serializers.BooleanField(required=False, default=True)
    # Optional: the branch used last time on this device. Ignored if no longer accessible.
    branch_id = serializers.UUIDField(required=False, allow_null=True)

    def validate(self, attrs):
        name = (attrs.get('username') or attrs.get('email') or '').strip()
        if not name:
            raise serializers.ValidationError({'username': 'Enter your username.'}, code='required')
        found = find_login_user(name)
        # one wording for every failure (no such account, wrong password, switched off, Google-only):
        # it never says whether an account exists. An unknown name still costs one password hash.
        if found is None:
            make_password(attrs['password'])
            user = None
        else:
            ok = found.is_active and not found.google_only and found.check_password(attrs['password'])
            user = found if ok else None
        if user is None:
            # the previous web app sends "email" and gets its old wording; the new one sends "username"
            wording = 'Invalid username or password.' if attrs.get('username') else 'Invalid email or password.'
            raise serializers.ValidationError(wording, code='authorization')
        attrs['user'] = user
        return attrs

def _normalised_email(value: str) -> str:
    return value.strip().lower()


class ForgotPasswordSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=254)


class ResetPasswordSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=254)
    code = serializers.CharField(max_length=12)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)


class OwnerEmailSendSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)

    def validate_email(self, value):
        return _normalised_email(value)


class OwnerEmailVerifySerializer(serializers.Serializer):
    code = serializers.CharField(max_length=12)


class SwitchBranchSerializer(serializers.Serializer):
    branch_id = serializers.UUIDField()


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False, min_length=8)

    def validate_current_password(self, value):
        if self.context['request'].user.google_only:
            raise serializers.ValidationError('This owner signs in with Google and has no password.')
        if not self.context['request'].user.check_password(value):
            raise serializers.ValidationError('Current password is incorrect.')
        return value

    def validate_new_password(self, value):
        try:
            validate_password(value, self.context['request'].user)
        except DjangoValidationError as e:
            raise serializers.ValidationError(list(e.messages))
        return value


# ── User management (Users menu: users.view/create/edit/delete) ─────────────

def is_owner_user(user):
    return UserRole.objects.filter(user=user, branch__isnull=True, role__name=OWNER_ROLE).exists()


def other_active_owner_exists(user):
    """Another owner who can really sign in (a password, or a Google-only owner with a linked list entry)."""
    owners = UserRole.objects.filter(branch__isnull=True, role__name=OWNER_ROLE).values('user')
    others = User.objects.filter(is_active=True, pk__in=owners).exclude(pk=user.pk)
    return any(can_sign_in(other) for other in others)


class OwnerSetPasswordSerializer(serializers.Serializer):
    """Users & passwords page: a new password for the user in context['target']. Write-only."""
    new_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)

    def validate_new_password(self, value):
        try:
            validate_password(value, self.context['target'])
        except DjangoValidationError as e:
            raise serializers.ValidationError(list(e.messages))
        return value


class OwnerGoogleEmailSerializer(serializers.ModelSerializer):
    """Owner access page: one Google account that may sign in as owner."""
    email = serializers.EmailField(max_length=254)
    added_by_name = serializers.CharField(source='added_by.full_name', read_only=True, default=None)
    is_you = serializers.SerializerMethodField()
    # the user with this email is switched off: Google sign-in is refused until an owner
    # switches the account on again (Users page). Being on the list never does that.
    account_off = serializers.SerializerMethodField()
    # someone has signed in with this email: the entry is tied to that Google account (the id itself is not sent)
    enrolled = serializers.SerializerMethodField()

    class Meta:
        model = OwnerGoogleEmail
        fields = ['id', 'email', 'added_by_name', 'created_at', 'is_you', 'account_off', 'enrolled']
        read_only_fields = ['id', 'added_by_name', 'created_at', 'is_you', 'account_off', 'enrolled']

    def get_enrolled(self, entry):
        return bool(entry.google_sub)

    def get_account_off(self, entry):
        return entry.account_is_off()

    def get_is_you(self, entry):
        request = self.context.get('request')
        return bool(request) and entry.is_for(request.user)

    def validate_email(self, value):
        value = value.strip().lower()
        if OwnerGoogleEmail.objects.filter(email=value).exists():
            raise serializers.ValidationError('This email is already on the list.', code='unique')
        return value


class UserRoleSerializer(serializers.ModelSerializer):
    role = serializers.PrimaryKeyRelatedField(queryset=Role.objects.all())
    branch = serializers.PrimaryKeyRelatedField(queryset=Branch.objects.all(), allow_null=True, required=False)
    role_name = serializers.CharField(source='role.name', read_only=True)
    branch_name = serializers.CharField(source='branch.name', read_only=True, default=None)

    class Meta:
        model = UserRole
        fields = ['id', 'role', 'role_name', 'branch', 'branch_name']
        read_only_fields = ['id', 'role_name', 'branch_name']


class StaffUserSerializer(serializers.ModelSerializer):
    """
    Create/edit users with their roles. Each role is organization-wide (branch = null)
    or for one branch. Branch assignments are derived from the branch roles.
    """
    roles = UserRoleSerializer(many=True, source='user_roles')
    username = serializers.CharField(max_length=40, required=False, allow_blank=True)
    email = serializers.EmailField(max_length=254, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, required=False, trim_whitespace=False)
    # approval PIN: 4–6 digits sets it, null removes it, "" or absent leaves it as it is
    pin = serializers.CharField(write_only=True, required=False, allow_null=True, allow_blank=True)
    has_pin = serializers.SerializerMethodField()
    # False = no password login at all (an owner account that signs in with Google only)
    has_password = serializers.SerializerMethodField()
    is_owner = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'full_name', 'phone', 'is_active', 'password', 'pin', 'has_pin', 'has_password',
                  'is_owner', 'roles', 'date_joined', 'last_login']
        read_only_fields = ['id', 'has_pin', 'has_password', 'is_owner', 'date_joined', 'last_login']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['username'] = data['username'] or ''
        data['email'] = data['email'] or ''
        return data

    def get_has_pin(self, user):
        return bool(user.pin_hash)

    def get_has_password(self, user):
        return user.has_usable_password()

    def validate_pin(self, value):
        if value is None or value == '':
            return value
        value = value.strip()
        if not PIN_RE.match(value):
            raise serializers.ValidationError('Use 4 to 6 digits.')
        if user_with_pin(value, exclude=self.instance):
            raise serializers.ValidationError('Someone else has this PIN. Choose another.')
        return value

    def get_is_owner(self, user):
        return any(ur.branch_id is None and ur.role.is_owner_role for ur in user.user_roles.all())

    def validate_username(self, value):
        value = clean_username(value)
        if not value:
            return None
        if not USERNAME_RE.match(value):
            raise serializers.ValidationError('Use letters, numbers, dots, dashes or underscores (up to 40).')
        qs = User.objects.filter(username__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('This username is already taken.')
        return value

    def validate_email(self, value):
        value = (value or '').strip().lower()
        if not value:
            return None
        qs = User.objects.filter(email__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('A user with this email already exists.')
        return value
    def validate_roles(self, value):
        if not value:
            raise serializers.ValidationError('Give the user at least one role.')
        seen = set()
        for item in value:
            key = (item['role'].id, item.get('branch') and item['branch'].id)
            if key in seen:
                raise serializers.ValidationError('The same role is listed twice for the same branch.')
            seen.add(key)
            if item['role'].is_owner_role and item.get('branch'):
                raise serializers.ValidationError('The Owner role applies to all branches; leave the branch empty.')
        if any(i['role'].is_owner_role for i in value) and not self.context.get('actor_is_owner'):
            raise serializers.ValidationError('Only an owner can give the Owner role.')
        return value

    def validate(self, attrs):
        if self.instance is None and not attrs.get('username') and not attrs.get('email'):
            raise serializers.ValidationError({'username': 'Enter a username.'})
        if self.instance is not None and not attrs.get('username', self.instance.username) and not attrs.get('email', self.instance.email):
            raise serializers.ValidationError({'username': 'A user needs a username or an email.'})
        password = attrs.get('password')
        if self.instance is None and not password:
            raise serializers.ValidationError({'password': 'Password is required.'})
        if password and self.instance is not None and self.instance.google_only:
            # an owner who signs in with Google only: a password would open a second way in
            raise serializers.ValidationError({'password': 'This owner signs in with Google and has no password.'})
        if password:
            probe = self.instance or User(username=attrs.get('username', ''), email=attrs.get('email', ''), full_name=attrs.get('full_name', ''))
            try:
                validate_password(password, probe)
            except DjangoValidationError as e:
                raise serializers.ValidationError({'password': list(e.messages)})

        # A Google-only owner has no password: switching them on without a listed address would give an
        # account nobody can sign in to (and that would still count as a backup owner).
        if (self.instance is not None and self.instance.google_only and not self.instance.is_active
                and attrs.get('is_active') is True and not has_listed_entry(self.instance)):
            raise serializers.ValidationError(
                {'is_active': 'This owner signs in with Google. Put their email on the Owner access page first.'}
            )

        # Never leave the business without an active owner.
        if self.instance is not None and is_owner_user(self.instance) and not other_active_owner_exists(self.instance):
            roles = attrs.get('user_roles')
            loses_owner = roles is not None and not any(
                i['role'].is_owner_role and not i.get('branch') for i in roles
            )
            if loses_owner or attrs.get('is_active') is False:
                raise serializers.ValidationError(
                    {'detail': 'This is the only active owner. Add another owner first.'}
                )
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        roles = validated_data.pop('user_roles')
        password = validated_data.pop('password')
        pin = validated_data.pop('pin', None)
        user = User.objects.create_user(password=password, **validated_data)
        if pin:
            user.pin_hash = hash_pin(user.id, pin)
            user.save(update_fields=['pin_hash'])
        self._save_roles(user, roles)
        return user

    @transaction.atomic
    def update(self, instance, validated_data):
        roles = validated_data.pop('user_roles', None)
        password = validated_data.pop('password', None)
        changed = []
        if 'pin' in validated_data:
            pin = validated_data.pop('pin')
            if pin is None:
                instance.pin_hash = ''
            elif pin:
                instance.pin_hash = hash_pin(instance.id, pin)
            changed.append('pin_hash')
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
            changed.append(attr)
        if password:
            instance.set_password(password)
            changed.append('password')
        # Only what this edit changes. A full save would write back every column as it was when
        # the user was loaded, and could undo a token_version raised meanwhile (sessions ended).
        if changed:
            instance.save(update_fields=changed)
        if roles is not None:
            self._save_roles(instance, roles)
        return instance

    @staticmethod
    def _save_roles(user, roles):
        """Replace the user's roles; keep branch assignments in step with the branch roles."""
        branch_ids = {i['branch'].id for i in roles if i.get('branch')}

        UserRole.objects.filter(user=user).delete()
        UserBranchAssignment.objects.filter(user=user).exclude(branch_id__in=branch_ids).delete()
        existing = set(UserBranchAssignment.objects.filter(user=user).values_list('branch_id', flat=True))
        UserBranchAssignment.objects.bulk_create(
            UserBranchAssignment(user=user, branch_id=b) for b in branch_ids - existing
        )
        UserRole.objects.bulk_create(
            UserRole(user=user, role=i['role'], branch=i.get('branch')) for i in roles
        )
