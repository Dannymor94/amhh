from django.urls import path
from django.contrib.auth.views import LoginView, LogoutView
from . import views, account_views, conversation_views, map_views, community_views, membership_views, inbox_views, rules_views

urlpatterns = [
    path('operations/rules/',rules_views.settings_page,name='automation_rules'),
    path('support/availability/',rules_views.available,name='support_availability'),
    path('listings/<int:pk>/lifecycle/',account_views.listing_transition,name='listing_transition'),
    path('inbox/',inbox_views.page,name='inbox'),
    path('inbox/<int:pk>/read/',inbox_views.read,name='notification_read'),
    path('login/',LoginView.as_view(template_name='spike/login.html'),name='login'),
    path('logout/',LogoutView.as_view(),name='logout'),
    path('signup/',membership_views.signup,name='signup'),
    path('membership/',membership_views.invite_page,name='invite'),
    path('membership/<int:pk>/decision/',membership_views.decision,name='membership_decision'),
    path('community/',community_views.center,name='community'),
    path('community/new/<str:kind>/',community_views.new_item,name='community_new'),
    path('community/action/<str:kind>/<int:pk>/',community_views.action,name='community_action'),
    path('support/',community_views.support,name='support'),
    path('map/',map_views.map_page,name='skill_map'),
    path('agreements/<int:pk>/thread/',conversation_views.thread_page,name='thread'),
    path('agreements/<int:pk>/messages/',conversation_views.message_send,name='message_send'),
    path('agreements/<int:pk>/review/',conversation_views.review_send,name='review_send'),
    path('me/',account_views.workspace_page,name='workspace'),
    path('me/profile/',account_views.profile_edit,name='profile_edit'),
    path('listings/new/',account_views.listing_new,name='listing_new'),
    path('applications/<int:pk>/accept/',account_views.application_accept,name='application_accept'),
    path('operations/', views.operations_dashboard, name='operations_dashboard'),
    path('', views.opportunities, name='opportunities'),
    path('listings/<int:pk>/', views.listing_detail, name='listing_detail'),
    path('listings/<int:pk>/apply/', views.listing_apply, name='listing_apply'),
    path('agreements/<int:pk>/', views.agreement_detail),
    path('agreements/<int:pk>/confirm/', views.agreement_confirm),
]
