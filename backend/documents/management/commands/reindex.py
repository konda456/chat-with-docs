from django.core.management.base import BaseCommand

from documents.models import DocumentVersion
from ingestion.pipeline import process_version
from rag.embeddings import get_embedder


class Command(BaseCommand):
    help = "Re-parse and re-embed every ready version (run after changing LOCAL_EMBEDDING_MODEL or the chunker)."

    def add_arguments(self, parser):
        parser.add_argument("--stale-only", action="store_true", help="Only versions embedded with another model.")

    def handle(self, *args, stale_only=False, **opts):
        model_id = get_embedder().model_id
        qs = DocumentVersion.objects.filter(status=DocumentVersion.Status.READY)
        if stale_only:
            qs = qs.exclude(chunks__embedding_model=model_id).distinct()
        ids = list(qs.values_list("id", flat=True))
        for i, vid in enumerate(ids, 1):
            process_version(vid)
            self.stdout.write(f"[{i}/{len(ids)}] version {vid}")
        self.stdout.write(self.style.SUCCESS(f"Reindexed {len(ids)} version(s) with {model_id}."))
