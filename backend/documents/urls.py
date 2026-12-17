from django.urls import path

from . import views

urlpatterns = [
    path("documents", views.documents),
    path("documents/url", views.documents_url),
    path("documents/<int:pk>", views.document_detail),
    path("documents/<int:pk>/versions", views.document_versions),
    path("documents/<int:pk>/refresh", views.document_refresh),
    path("versions/<int:pk>", views.version_detail),
    path("versions/<int:pk>/activate", views.version_activate),
    path("versions/<int:pk>/file", views.version_file),
    path("chunks/<int:pk>", views.chunk_detail),
]
