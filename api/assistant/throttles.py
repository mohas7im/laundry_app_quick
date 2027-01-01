from django.db import transaction
from django.utils import timezone
from rest_framework.throttling import SimpleRateThrottle

from .models import RequestWindow


class OwnerRequestThrottle(SimpleRateThrottle):
    """Keep a rolling per-owner window shared by all Django workers."""

    @transaction.atomic
    def allow_request(self, request, view) -> bool:
        window, _ = RequestWindow.objects.select_for_update().get_or_create(
            user=request.user, scope=self.scope,
        )
        self.now = timezone.now().timestamp()
        self.history = [stamp for stamp in window.timestamps if stamp > self.now - self.duration]
        if len(self.history) >= self.num_requests:
            return False
        window.timestamps = [self.now, *self.history]
        window.save(update_fields=('timestamps',))
        return True


class ChatThrottle(OwnerRequestThrottle):
    scope = 'chat'
    rate = '10/min'


class ChatStreamThrottle(OwnerRequestThrottle):
    scope = 'chat_stream'  # Talking sends many short questions.
    rate = '30/min'


class TalkThrottle(OwnerRequestThrottle):
    scope = 'talk'
    rate = '200/min'


class ToolThrottle(OwnerRequestThrottle):
    scope = 'tool'
    rate = '60/min'


class ShareThrottle(OwnerRequestThrottle):
    scope = 'share'
    rate = '10/day'
