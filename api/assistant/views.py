from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import Throttled
from rest_framework.views import APIView

from accounts.access import IsOwner
from common.pagination import Pagination
from common.results import BaseResult, ErrorCode
from reports.owner_views import _branch_id

from .budget import VOICE_BUDGET_MESSAGE, record_voice_usage
from .chat import answer, past_report, statement
from .config import AssistantUnavailable, env_value
from .conversations import context_for, conversations_for, save_turn
from .memory import memory_summary
from .models import BusinessFact, Conversation, IdeaDraft
from .onboarding import confirm_fact
from .realtime import start_voice, voice_lease, voice_tool
from .records import FactSerializer, IdeaSerializer, share_idea
from .throttles import ChatThrottle, ShareThrottle, ToolThrottle
from .tools import Metrics, Scope, run_tool
from .welcome import welcome_for


class OwnerAssistantView(APIView):
    permission_classes = (IsOwner,)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response['Cache-Control'] = 'no-store'
        return response

    def handle_exception(self, exc: Exception):
        if isinstance(exc, AssistantUnavailable):
            return BaseResult.failure(exc.code, str(exc)).to_response()
        if isinstance(exc, Throttled):
            exc.detail = 'Let’s pause for a bit, Boss. You can try again later.'
        return super().handle_exception(exc)


def validated(serializer_type, request) -> dict:
    serializer = serializer_type(data=request.data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class Turn(serializers.Serializer):
    role = serializers.ChoiceField(choices=('user', 'assistant'))
    content = serializers.CharField(max_length=1500)


class ChatInput(serializers.Serializer):
    question = serializers.CharField(max_length=1500)
    deep = serializers.BooleanField(default=False)
    structured = serializers.BooleanField(default=False)
    plan_b = serializers.BooleanField(default=False)
    history = Turn(many=True, max_length=12, default=list)
    conversation_id = serializers.UUIDField(required=False, allow_null=True)
    quick = serializers.ChoiceField(choices=('sales', 'sales_today', 'money', 'attention', 'overdue', 'unpaid'), required=False)


QUICK_TOOLS = {
    'sales': ('sales_trend', {'period': 'week', 'granularity': 'day'}),
    'sales_today': ('sales_trend', {'period': 'today', 'granularity': 'hour'}),
    'money': ('money_due', {'aging': True}),
    'attention': ('orders_backlog', {}),
    'overdue': ('find_orders', {'filters': {'overdue': True}}),
    'unpaid': ('money_due_by_customer', {'aging': True}),
}


class ChatView(OwnerAssistantView):
    throttle_classes = (ChatThrottle,)

    def post(self, request):
        data = validated(ChatInput, request)
        scope = Scope(_branch_id(request))
        sent = timezone.localtime()
        conversation = None
        if data.get('conversation_id') is not None:
            conversation = get_object_or_404(conversations_for(request.user, scope.branch_id), pk=data['conversation_id'])
        history = context_for(conversation) if 'conversation_id' in data else data['history']
        coverage = scope.coverage(sent)
        plain = data['structured'] and not data['deep'] and 'quick' not in data
        result = statement(request.user, scope, data['question'], coverage) if plain else None
        if result is None:
            result = answer(request.user, scope, data['question'], coverage, deep=data['deep'],
                            history=history, structured=data['structured'],
                            prefetch=QUICK_TOOLS.get(data.get('quick')) or past_report(data['question']),
                            memory=memory_summary(request.user) if data['plan_b'] else None)
        if data['plan_b']:
            result['data_source'] = 'live' if env_value('ASSISTANT_DATA_SOURCE', 'test').lower() == 'live' else 'test'
        if 'conversation_id' in data:
            result['conversation_id'] = str(save_turn(
                request.user, scope.branch_id, conversation, data['question'], sent, result,
            ))
        return BaseResult.ok(result).to_response()


class WelcomeView(OwnerAssistantView):
    permission_classes = (IsOwner,)

    def get(self, request):
        metrics = Metrics(Scope(_branch_id(request)), timezone.localtime())
        return BaseResult.ok(welcome_for(request.user, metrics)).to_response()


class SdpInput(serializers.Serializer):
    sdp = serializers.CharField(min_length=20, max_length=24_000, trim_whitespace=False)


class VoiceView(OwnerAssistantView):
    def post(self, request):
        sdp = validated(SdpInput, request)['sdp']
        if not sdp.startswith('v=0'):
            raise serializers.ValidationError({'sdp': 'A valid WebRTC offer is required.'})
        return BaseResult.ok(start_voice(request.user, Scope(_branch_id(request)), sdp)).to_response(
            headers={'Cache-Control': 'no-store'})


class ToolInput(serializers.Serializer):
    name = serializers.CharField(max_length=40)
    arguments = serializers.DictField()
    lease = serializers.UUIDField(required=False)


class ToolView(OwnerAssistantView):
    throttle_classes = (ToolThrottle,)

    def post(self, request):
        data = validated(ToolInput, request)
        name, arguments = data['name'], data['arguments']
        if 'lease' in data:
            result = voice_tool(request.user, voice_lease(request.user, data['lease']), name, arguments)
        else:
            result = run_tool(name, arguments, request.user, Scope(_branch_id(request)))
        return BaseResult.ok(result).to_response()


class UsageInput(serializers.Serializer):
    lease = serializers.UUIDField()
    response_id = serializers.RegexField(r'\A[A-Za-z0-9_-]+\Z', max_length=100)
    input_tokens = serializers.IntegerField(min_value=0, max_value=128_000)
    output_tokens = serializers.IntegerField(min_value=0, max_value=4096)
    input_audio_tokens = serializers.IntegerField(min_value=0, required=False)
    output_audio_tokens = serializers.IntegerField(min_value=0, required=False)
    cached_text_tokens = serializers.IntegerField(min_value=0, default=0)
    cached_audio_tokens = serializers.IntegerField(min_value=0, default=0)

    def validate(self, attrs: dict) -> dict:
        audio_in = attrs.get('input_audio_tokens', attrs['input_tokens'])
        audio_out = attrs.get('output_audio_tokens', attrs['output_tokens'])
        if (audio_in + attrs['cached_text_tokens'] > attrs['input_tokens']
                or attrs['cached_audio_tokens'] > audio_in or audio_out > attrs['output_tokens']):
            raise serializers.ValidationError('Voice token details must fit within the reported token totals.')
        return attrs


class VoiceUsageView(OwnerAssistantView):
    # No branch data is returned. A session's usage is scoped to the owner who started it.
    def post(self, request):
        data = validated(UsageInput, request)
        lease = voice_lease(request.user, data.pop('lease'))
        if record_voice_usage(lease, **data):
            raise AssistantUnavailable(VOICE_BUDGET_MESSAGE, ErrorCode.TOO_MANY_REQUESTS)
        return BaseResult.ok().to_response()


class RecordPage(Pagination):
    always_paginate = True


class ConversationSummary(serializers.ModelSerializer):
    class Meta:
        model = Conversation
        fields = ('id', 'title', 'updated_at')


class ConversationListView(OwnerAssistantView):
    def get(self, request):
        pager = RecordPage()
        rows = pager.paginate_queryset(conversations_for(request.user, _branch_id(request)), request)
        return BaseResult.ok(pager.get_paginated_response(ConversationSummary(rows, many=True).data).data).to_response()


class ConversationView(OwnerAssistantView):
    def get(self, request, pk):
        conversation = get_object_or_404(conversations_for(request.user, _branch_id(request)), pk=pk)
        turns = list(conversation.turns.values('question', 'sent', 'result'))
        return BaseResult.ok({'id': str(conversation.pk), 'turns': turns}).to_response()


class RecordsView(OwnerAssistantView):
    # Owner-confirmed facts and owner-authored ideas are organization-wide business records.
    model = None
    serializer_class = None

    def get(self, request):
        pager = RecordPage()
        rows = pager.paginate_queryset(self.model.objects.all(), request)
        return BaseResult.ok(pager.get_paginated_response(self.serializer_class(rows, many=True).data).data).to_response()

    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return BaseResult.ok(serializer.data).to_response(status=201)


class FactsView(RecordsView):
    model = BusinessFact
    serializer_class = FactSerializer


class ConfirmFactInput(serializers.Serializer):
    confirmation = serializers.CharField(max_length=9000)


class ConfirmFactView(OwnerAssistantView):
    # Facts are organization-wide Owner records. The proposal is bound to the confirming owner.
    def post(self, request):
        token = validated(ConfirmFactInput, request)['confirmation']
        return BaseResult.ok(FactSerializer(confirm_fact(request.user, token)).data).to_response()


class FactView(OwnerAssistantView):
    @transaction.atomic
    def patch(self, request, pk: int):
        fact = get_object_or_404(BusinessFact.objects.select_for_update(), pk=pk)
        serializer = FactSerializer(fact, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return BaseResult.ok(serializer.data).to_response()


class IdeasView(RecordsView):
    model = IdeaDraft
    serializer_class = IdeaSerializer


class ShareView(OwnerAssistantView):
    throttle_classes = (ShareThrottle,)

    def post(self, request, pk: int):
        recipient = env_value('SALMAN_EMAIL', 'salmaanfariz00@gmail.com')
        return BaseResult.ok(IdeaSerializer(share_idea(pk, recipient)).data).to_response()
