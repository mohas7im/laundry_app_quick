import uuid
from typing import ClassVar

from django.conf import settings
from django.db import models


class BusinessFact(models.Model):
    key = models.CharField(max_length=100, unique=True)
    value = models.CharField(max_length=500)
    source = models.CharField(max_length=200)
    effective_date = models.DateField()
    history = models.JSONField(default=list, blank=True)

    class Meta:
        ordering: ClassVar[list[str]] = ['key']


class BossMemory(models.Model):
    class Kind(models.TextChoices):
        STYLE = 'style', 'Style'
        MOOD = 'mood_pattern', 'Mood pattern'
        INTEREST = 'interest', 'Interest'
        NEED = 'need', 'Need'
        TAUGHT = 'taught', 'Taught'
        CORRECTION = 'correction', 'Correction'
        UNDERSTOOD = 'understood', 'Understood'
        ANSWERED = 'asked_question', 'Answered question'
        PREFERENCE = 'preference', 'Preference'

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    kind = models.CharField(max_length=16, choices=Kind)
    text = models.CharField(max_length=280)
    fingerprint = models.CharField(max_length=64)
    topic = models.CharField(max_length=12, blank=True)
    source_message_date = models.DateTimeField()
    confidence = models.PositiveSmallIntegerField()
    active = models.BooleanField(default=True)
    history = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ('-source_message_date', '-pk')
        constraints = (models.UniqueConstraint(fields=('owner', 'fingerprint'), name='assistant_owner_memory_uq'),)


class IdeaDraft(models.Model):
    class Status(models.TextChoices):
        DRAFT = 'draft', 'Draft'
        SHARED = 'shared', 'Shared'

    title = models.CharField(max_length=160)
    problem = models.CharField(max_length=2000)
    proposal = models.CharField(max_length=3000)
    acceptance_criteria = models.CharField(max_length=2000)
    status = models.CharField(max_length=10, choices=Status, default=Status.DRAFT)
    shared_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering: ClassVar[list[str]] = ['-pk']


class SpendLock(models.Model):
    """Singleton row used to serialize admission to the shared Assistant budget."""


class Usage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    model = models.CharField(max_length=80)
    usd = models.DecimalField(max_digits=14, decimal_places=8)
    input_tokens = models.PositiveBigIntegerField(default=0)
    output_tokens = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class VoiceLease(models.Model):
    usage = models.OneToOneField(Usage, primary_key=True, on_delete=models.CASCADE)
    branch = models.ForeignKey('branches.Branch', null=True, on_delete=models.CASCADE)
    expires_at = models.DateTimeField()
    tool_calls = models.PositiveSmallIntegerField(default=0)
    reserved_usd = models.DecimalField(max_digits=14, decimal_places=8, db_default='0.50')


class VoiceUsageEvent(models.Model):
    lease = models.ForeignKey(VoiceLease, on_delete=models.CASCADE)
    response_id = models.CharField(max_length=100)

    class Meta:
        constraints = (models.UniqueConstraint(fields=('lease', 'response_id'), name='assistant_voice_response_uq'),)


class ToolAudit(models.Model):
    name = models.CharField(max_length=40)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    scope = models.CharField(max_length=36)  # Branch UUID, or "all" for the organization-wide Owner role.
    arguments_summary = models.JSONField(default=dict, db_default={})
    outcome = models.CharField(max_length=20)
    created_at = models.DateTimeField(auto_now_add=True)


class RequestWindow(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    scope = models.CharField(max_length=20)
    timestamps = models.JSONField(default=list)

    class Meta:
        constraints = (models.UniqueConstraint(fields=('user', 'scope'), name='assistant_request_window_uq'),)


class Conversation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    branch = models.ForeignKey('branches.Branch', null=True, on_delete=models.CASCADE)
    title = models.CharField(max_length=160)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-updated_at', '-pk')
        indexes = (models.Index(fields=('owner', 'branch', '-updated_at'), name='assistant_chat_history_idx'),)


class ConversationTurn(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name='turns')
    question = models.CharField(max_length=1500)
    sent = models.DateTimeField()
    result = models.JSONField()

    class Meta:
        ordering = ('pk',)
