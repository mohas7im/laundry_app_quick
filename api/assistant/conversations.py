from datetime import datetime
from uuid import UUID

from django.db import transaction
from django.db.models.functions import Now

from .models import Conversation, ConversationTurn


def conversations_for(owner, branch_id: UUID | None):
    return Conversation.objects.filter(owner=owner, branch_id=branch_id)


def context_for(conversation: Conversation | None) -> list[dict]:
    if conversation is None:
        return []
    recent = list(conversation.turns.order_by('-pk').values_list('question', 'result')[:6])
    return [
        message
        for question, result in reversed(recent)
        for message in (
            {'role': 'user', 'content': question},
            {'role': 'assistant', 'content': result['answer'][:1500]},
        )
    ]


@transaction.atomic
def save_turn(owner, branch_id: UUID | None, conversation: Conversation | None,
              question: str, sent: datetime, result: dict) -> UUID:
    if conversation is None:
        conversation = Conversation.objects.create(owner=owner, branch_id=branch_id, title=question[:160])
    else:
        # The update locks the conversation while appending a turn and updating its position in History.
        conversations_for(owner, branch_id).filter(pk=conversation.pk).update(updated_at=Now())
    # Confirmation tokens belong to the live reply. Store the transcript without those actions.
    ConversationTurn.objects.create(conversation=conversation, question=question, sent=sent,
                                    result={**result, 'fact_proposals': []})
    return conversation.pk
