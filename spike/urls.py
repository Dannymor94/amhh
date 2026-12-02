from django.urls import path
from . import views, account_views

urlpatterns = [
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
