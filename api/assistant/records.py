from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers

from .config import AssistantUnavailable
from .models import BusinessFact, IdeaDraft


class FactSerializer(serializers.ModelSerializer):
    class Meta:
        model = BusinessFact
        fields = ('id', 'key', 'value', 'source', 'effective_date', 'history')
        read_only_fields = ('history',)

    def update(self, instance: BusinessFact, validated_data: dict) -> BusinessFact:
        if any(getattr(instance, field) != value for field, value in validated_data.items()):
            instance.history = [*instance.history, {
                'key': instance.key, 'value': instance.value, 'source': instance.source,
                'effective_date': instance.effective_date.isoformat(), 'recorded_until': timezone.now().isoformat(),
            }]
        return super().update(instance, validated_data)


class IdeaSerializer(serializers.ModelSerializer):
    class Meta:
        model = IdeaDraft
        fields = ('id', 'title', 'problem', 'proposal', 'acceptance_criteria', 'status', 'shared_at')
        read_only_fields = ('status', 'shared_at')


@transaction.atomic
def share_idea(pk: int, recipient: str) -> IdeaDraft:
    idea = get_object_or_404(IdeaDraft.objects.select_for_update(), pk=pk)
    if idea.shared_at is not None:
        return idea
    if not recipient or settings.MAILERS['default']['BACKEND'].endswith('.console.EmailBackend'):
        raise AssistantUnavailable('Your idea is saved, Boss. I can’t email it right now.')
    body = (f'{idea.title}\n\nProblem\n{idea.problem}\n\nProposal\n{idea.proposal}\n\n'
            f'Acceptance criteria\n{idea.acceptance_criteria}\n')
    try:
        sent = send_mail('Comfort Plus Laundry - idea for review', body, settings.DEFAULT_FROM_EMAIL, [recipient])
    except (OSError, ValueError) as exc:
        raise AssistantUnavailable('Your idea is saved, Boss. I couldn’t send the email. Try again later.') from exc
    if not sent:
        raise AssistantUnavailable('Your idea is saved, Boss. I couldn’t send the email. Try again later.')
    idea.status = IdeaDraft.Status.SHARED
    idea.shared_at = timezone.now()
    idea.save(update_fields=['status', 'shared_at'])
    return idea
