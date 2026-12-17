"""Document API. Every lookup goes through `.for_user(request.user)`: another user's id is a 404."""
from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response

from . import services
from .models import Chunk, Document, DocumentVersion


def version_json(v: DocumentVersion) -> dict:
    return {
        "id": v.id,
        "version_no": v.version_no,
        "filename": v.filename,
        "file_type": v.file_type,
        "file_size": v.file_size,
        "status": v.status,
        "error": v.error,
        "is_active": v.is_active,
        "page_count": v.page_count,
        "chunk_count": v.chunk_count,
        "table_count": v.table_count,
        "created_at": v.created_at.isoformat(),
        "processed_at": v.processed_at.isoformat() if v.processed_at else None,
    }


def document_json(d: Document) -> dict:
    versions = sorted(d.versions.all(), key=lambda v: -v.version_no)
    active = next((v for v in versions if v.is_active), None)
    return {
        "id": d.id,
        "title": d.title,
        "source_url": d.source_url,
        "whole_site": d.whole_site,
        "created_at": d.created_at.isoformat(),
        "updated_at": d.updated_at.isoformat(),
        "active_version": active.version_no if active else None,
        "versions": [version_json(v) for v in versions],
    }


def _my_document(request, pk) -> Document:
    return get_object_or_404(Document.objects.for_user(request.user), pk=pk)


def _my_version(request, pk) -> DocumentVersion:
    return get_object_or_404(DocumentVersion.objects.for_user(request.user).select_related("document"), pk=pk)


def _upload(request, document=None):
    upload = request.FILES.get("file")
    if upload is None:
        return Response({"error": "No file uploaded (expected form field 'file')."}, status=400)
    try:
        version, is_new_version = services.create_version(
            request.user, upload, document=document, title=str(request.data.get("title", ""))
        )
    except services.UploadError as e:
        return Response({"error": str(e)}, status=e.status)
    version.refresh_from_db()
    doc = Document.objects.prefetch_related("versions").get(pk=version.document_id)
    return Response(
        {"document": document_json(doc), "version": version_json(version), "is_new_version": is_new_version},
        status=201,
    )


@api_view(["GET", "POST"])
@parser_classes([MultiPartParser, JSONParser])
def documents(request):
    if request.method == "POST":
        return _upload(request)
    docs = Document.objects.for_user(request.user).prefetch_related("versions").order_by("-updated_at")
    return Response({"documents": [document_json(d) for d in docs]})


@api_view(["POST"])
def documents_url(request):
    """Add a web page or a whole website. An address already added is refreshed."""
    try:
        doc, is_new = services.create_web_document(
            request.user, str(request.data.get("url", "")), whole_site=request.data.get("whole_site") is True
        )
    except services.UploadError as e:
        return Response({"error": str(e)}, status=e.status)
    doc = Document.objects.prefetch_related("versions").get(pk=doc.pk)
    return Response({"document": document_json(doc), "is_new": is_new}, status=201 if is_new else 202)


@api_view(["POST"])
def document_refresh(request, pk):
    """Read a web document again. Changed content becomes a new version; unchanged content does not."""
    doc = _my_document(request, pk)
    try:
        services.refresh_web_document(doc)
    except services.UploadError as e:
        return Response({"error": str(e)}, status=e.status)
    doc = Document.objects.prefetch_related("versions").get(pk=doc.pk)
    return Response(document_json(doc), status=202)


@api_view(["GET", "DELETE"])
def document_detail(request, pk):
    doc = _my_document(request, pk)
    if request.method == "DELETE":
        services.delete_document(doc)
        return Response(status=204)
    return Response(document_json(doc))


@api_view(["POST"])
@parser_classes([MultiPartParser])
def document_versions(request, pk):
    """Explicit "upload new version" of an existing document."""
    return _upload(request, document=_my_document(request, pk))


@api_view(["DELETE"])
def version_detail(request, pk):
    services.delete_version(_my_version(request, pk))
    return Response(status=204)


@api_view(["POST"])
def version_activate(request, pk):
    """Roll back / forward: make a ready version the active one."""
    v = _my_version(request, pk)
    if v.status != DocumentVersion.Status.READY:
        return Response({"error": "Only a version that finished processing can be made active."}, status=400)
    services.activate(v)
    doc = Document.objects.prefetch_related("versions").get(pk=v.document_id)
    return Response(document_json(doc))


@api_view(["GET"])
def version_file(request, pk):
    v = _my_version(request, pk)
    path = settings.UPLOAD_DIR / v.file_path
    if not path.exists():
        raise Http404
    return FileResponse(open(path, "rb"), as_attachment=False, filename=v.filename)


def chunk_json(c: Chunk) -> dict:
    return {
        "id": c.id,
        "document_id": c.document_id,
        "document_title": c.document.title,
        "version_id": c.version_id,
        "version_no": c.version.version_no,
        "filename": c.version.filename,
        "is_active": c.is_active,
        "chunk_index": c.chunk_index,
        "kind": c.kind,
        "page_start": c.page_start,
        "page_end": c.page_end,
        "section": c.section,
        "source_url": c.source_url or "",
        "content": c.content,
    }


@api_view(["GET"])
def chunk_detail(request, pk):
    c = get_object_or_404(Chunk.objects.for_user(request.user).select_related("document", "version"), pk=pk)
    return Response(chunk_json(c))
