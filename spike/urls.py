from django.urls import path
from . import views

urlpatterns = [
    path('agreements/<int:pk>/', views.agreement_detail),
    path('agreements/<int:pk>/confirm/', views.agreement_confirm),
]
