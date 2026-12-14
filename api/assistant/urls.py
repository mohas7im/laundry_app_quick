from django.urls import path

from .memory_views import MemoryListView, MemoryView
from .views import (
    ChatView,
    ConfirmFactView,
    ConversationListView,
    ConversationView,
    FactsView,
    FactView,
    IdeasView,
    ShareView,
    ToolView,
    VoiceUsageView,
    VoiceView,
    WelcomeView,
)

urlpatterns = [
    path('chat/', ChatView.as_view()),
    path('conversations/', ConversationListView.as_view()),
    path('conversations/<uuid:pk>/', ConversationView.as_view()),
    path('welcome/', WelcomeView.as_view()),
    path('memory/', MemoryListView.as_view()),
    path('memory/<int:pk>/', MemoryView.as_view()),
    path('voice/', VoiceView.as_view()),
    path('voice/usage/', VoiceUsageView.as_view()),
    path('tool/', ToolView.as_view()),
    path('facts/', FactsView.as_view()),
    path('facts/confirm/', ConfirmFactView.as_view()),
    path('facts/<int:pk>/', FactView.as_view()),
    path('ideas/', IdeasView.as_view()),
    path('ideas/<int:pk>/share/', ShareView.as_view()),
]
