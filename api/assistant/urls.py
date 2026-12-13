from django.urls import path

from .views import (
    ChatView,
    ConfirmFactView,
    FactsView,
    FactView,
    IdeasView,
    ShareView,
    ToolView,
    VoiceUsageView,
    VoiceView,
)

urlpatterns = [
    path('chat/', ChatView.as_view()),
    path('voice/', VoiceView.as_view()),
    path('voice/usage/', VoiceUsageView.as_view()),
    path('tool/', ToolView.as_view()),
    path('facts/', FactsView.as_view()),
    path('facts/confirm/', ConfirmFactView.as_view()),
    path('facts/<int:pk>/', FactView.as_view()),
    path('ideas/', IdeasView.as_view()),
    path('ideas/<int:pk>/share/', ShareView.as_view()),
]
