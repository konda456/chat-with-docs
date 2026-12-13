import sys

from django.core.management.base import BaseCommand

from config.env import CONFIG, problems


class Command(BaseCommand):
    help = "Validate .env before starting. Exits non-zero with readable messages if something is missing."

    def handle(self, *args, **opts):
        errs = problems(CONFIG)
        if errs:
            self.stderr.write(self.style.ERROR("\nConfiguration problems in .env:\n"))
            for e in errs:
                self.stderr.write(self.style.ERROR(f"  - {e}"))
            self.stderr.write("\nEdit .env in the repo root (see .env.example), then run `npm run dev` again.\n")
            sys.exit(1)
        self.stdout.write(
            self.style.SUCCESS(
                f"Config OK: LLM={CONFIG.llm_provider}:{CONFIG.llm_model}  embeddings={CONFIG.embedding_provider}  "
                f"min_similarity={CONFIG.min_similarity}"
            )
        )
