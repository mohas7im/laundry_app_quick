from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers

from common.results import BaseResult

from .memory import safe_memory_text
from .models import BossMemory
from .views import OwnerAssistantView, RecordPage


class MemorySerializer(serializers.ModelSerializer):
    text = serializers.CharField(max_length=280, validators=[safe_memory_text])

    class Meta:
        model = BossMemory
        fields = ('id', 'kind', 'text', 'source_message_date', 'confidence', 'active', 'history')
        read_only_fields = ('kind', 'source_message_date', 'confidence', 'history')

    def update(self, instance, validated_data):
        if any(getattr(instance, field) != value for field, value in validated_data.items()):
            instance.history = [*instance.history[-19:], {
                'text': instance.text, 'active': instance.active, 'changed_at': timezone.now().isoformat(),
            }]
        # Keep the original extraction fingerprint so extracting the same note cannot overwrite an edit.
        return super().update(instance, validated_data)


class MemoryListView(OwnerAssistantView):
    # Personal notes are scoped to their owner and contain no branch records.
    def get(self, request):
        pager = RecordPage()
        rows = pager.paginate_queryset(BossMemory.objects.filter(owner=request.user), request)
        return BaseResult.ok(pager.get_paginated_response(MemorySerializer(rows, many=True).data).data).to_response()


class MemoryView(OwnerAssistantView):
    # Every mutation is scoped to the authenticated owner.
    @transaction.atomic
    def patch(self, request, pk: int):
        memory = get_object_or_404(BossMemory.objects.select_for_update(), owner=request.user, pk=pk)
        serializer = MemorySerializer(memory, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return BaseResult.ok(serializer.data).to_response()

    def delete(self, request, pk: int):
        get_object_or_404(BossMemory, owner=request.user, pk=pk).delete()
        return BaseResult.ok().to_response()
