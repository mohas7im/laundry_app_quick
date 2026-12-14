from django.urls import path
from rest_framework.routers import DefaultRouter

from . import code_views, google_views, views

auth_urlpatterns = [
    path('csrf/', views.CsrfView.as_view(), name='auth-csrf'),
    path('login/', views.LoginView.as_view(), name='auth-login'),
    path('refresh/', views.RefreshView.as_view(), name='auth-refresh'),
    path('logout/', views.LogoutView.as_view(), name='auth-logout'),
    path('me/', views.MeView.as_view(), name='auth-me'),
    path('switch-branch/', views.SwitchBranchView.as_view(), name='auth-switch-branch'),
    path('change-password/', views.ChangePasswordView.as_view(), name='auth-change-password'),
    # forgot password: the code goes to the owner's verified email
    path('forgot-password/', code_views.ForgotPasswordView.as_view(), name='auth-forgot-password'),
    path('forgot-password/confirm/', code_views.ResetPasswordView.as_view(), name='auth-forgot-password-confirm'),
    # the owner verifies their email ("profile not complete")
    path('owner-email/', code_views.OwnerEmailView.as_view(), name='auth-owner-email'),
    path('owner-email/send-code/', code_views.OwnerEmailSendCodeView.as_view(), name='auth-owner-email-send'),
    path('owner-email/verify/', code_views.OwnerEmailVerifyView.as_view(), name='auth-owner-email-verify'),
    # owner sign-in with Google (off until the GOOGLE_OAUTH_* settings are there)
    path('google/', google_views.GoogleConfigView.as_view(), name='auth-google'),
    path('google/start/', google_views.GoogleStartView.as_view(), name='auth-google-start'),
    path('google/callback/', google_views.GoogleCallbackView.as_view(), name='auth-google-callback'),
]

router = DefaultRouter(trailing_slash=True)
router.register('users', views.StaffUserViewSet, basename='user')
router.register('owner/google-emails', google_views.OwnerGoogleEmailViewSet, basename='owner-google-email')

urlpatterns = [
    *router.urls,
    path('owner/users/<uuid:user_id>/set-password/', views.OwnerSetPasswordView.as_view(), name='owner-set-password'),
]
