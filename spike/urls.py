from django.urls import path
from . import views

urlpatterns = [
    path('operations/', views.operations_dashboard, name='operations_dashboard'),
    path('', views.opportunities, name='opportunities'),
    path('listings/<int:pk>/', views.listing_detail, name='listing_detail'),
    path('listings/<int:pk>/apply/', views.listing_apply, name='listing_apply'),
    path('agreements/<int:pk>/', views.agreement_detail),
    path('agreements/<int:pk>/confirm/', views.agreement_confirm),
]
