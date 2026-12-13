from django.urls import path

from . import views

urlpatterns = [
    path("threads", views.threads),
    path("threads/<int:pk>", views.thread_detail),
    path("threads/<int:pk>/messages", views.thread_messages),
]
