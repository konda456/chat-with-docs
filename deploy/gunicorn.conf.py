# Gunicorn config for the Django API. Run from backend/: gunicorn -c ../deploy/gunicorn.conf.py config.wsgi
bind = "127.0.0.1:8000"  # only nginx -> Next.js reach it; never exposed directly
# One process: ingestion runs in background threads inside it, and SQLite has a single writer.
workers = 1
threads = 8
timeout = 150  # a grounded answer can take a while
accesslog = "-"
errorlog = "-"


def post_worker_init(worker):
    """Resume ingestion that a restart interrupted (runserver does this via RUN_MAIN in dev)."""
    from ingestion.pipeline import resume_unfinished

    resume_unfinished()
