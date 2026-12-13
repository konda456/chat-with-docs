"""Chat API: threads and grounded answers. Scoped with `.for_user()` like everything else."""
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view
from rest_framework.response import Response

from documents.models import Document
from documents.views import chunk_json
from rag.answer import answer_question
from rag.embeddings import EmbeddingError
from rag.llm import LLMError

from .models import Citation, Message, Thread

MAX_QUESTION_CHARS = 4000


def thread_json(t: Thread) -> dict:
    return {"id": t.id, "title": t.title, "created_at": t.created_at.isoformat(), "updated_at": t.updated_at.isoformat()}


def message_json(m: Message) -> dict:
    cites = []
    for c in m.citations.all():
        cj = chunk_json(c.chunk)
        cj["number"] = c.number
        cj["score"] = round(c.score, 3)
        cites.append(cj)
    return {
        "id": m.id,
        "role": m.role,
        "content": m.content,
        "grounded": m.grounded,
        "redacted": m.redacted,
        "created_at": m.created_at.isoformat(),
        "citations": cites,
    }


def _messages(thread):
    return thread.messages.prefetch_related("citations__chunk__document", "citations__chunk__version")


@api_view(["GET", "POST"])
def threads(request):
    if request.method == "POST":
        t = Thread.objects.create(user=request.user)
        return Response(thread_json(t), status=201)
    return Response({"threads": [thread_json(t) for t in Thread.objects.for_user(request.user)]})


@api_view(["GET", "DELETE"])
def thread_detail(request, pk):
    t = get_object_or_404(Thread.objects.for_user(request.user), pk=pk)
    if request.method == "DELETE":
        t.delete()
        return Response(status=204)
    return Response({**thread_json(t), "messages": [message_json(m) for m in _messages(t)]})


@api_view(["POST"])
def thread_messages(request, pk):
    t = get_object_or_404(Thread.objects.for_user(request.user), pk=pk)
    question = str(request.data.get("content", "")).strip()
    if not question:
        return Response({"error": "Ask a question."}, status=400)
    if len(question) > MAX_QUESTION_CHARS:
        return Response({"error": f"Questions are limited to {MAX_QUESTION_CHARS} characters."}, status=400)

    # Optional filter to specific documents; ids that aren't the user's are silently dropped.
    doc_ids = request.data.get("document_ids") or None
    if doc_ids:
        try:
            wanted = [int(x) for x in doc_ids]
        except (TypeError, ValueError):
            return Response({"error": "document_ids must be a list of ids."}, status=400)
        doc_ids = list(Document.objects.for_user(request.user).filter(id__in=wanted).values_list("id", flat=True))
        if not doc_ids:
            return Response({"error": "None of the selected documents exist."}, status=400)

    history = [{"role": m.role, "content": m.content} for m in t.messages.filter(redacted=False)]
    try:
        ans = answer_question(request.user, question, history=history, document_ids=doc_ids)
    except LLMError as e:
        return Response({"error": f"The language model is unavailable: {e}"}, status=502)
    except EmbeddingError as e:
        return Response({"error": str(e)}, status=502)

    with transaction.atomic():
        user_msg = Message.objects.create(user=request.user, thread=t, role="user", content=question)
        bot = Message.objects.create(
            user=request.user, thread=t, role="assistant", content=ans.text, grounded=ans.grounded
        )
        Citation.objects.bulk_create(
            Citation(
                user=request.user,
                message=bot,
                number=i,
                chunk=h.chunk,
                document_id=h.chunk.document_id,
                version_id=h.chunk.version_id,
                score=h.score,
            )
            for i, h in enumerate(ans.sources, 1)
        )
        if t.title == "New chat":
            t.title = question[:80] + ("…" if len(question) > 80 else "")
        t.save()

    bot = _messages(t).get(pk=bot.pk)
    return Response({"user_message": message_json(user_msg), "assistant_message": message_json(bot)}, status=201)
