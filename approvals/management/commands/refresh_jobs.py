"""Poll the worker for any documents still queued/running and update them.

In a real deployment this would be a scheduled task (cron / Celery beat).
"""

from django.core.management.base import BaseCommand

from approvals import services
from approvals.models import Document, ParseStatus


class Command(BaseCommand):
    help = "Refresh parse job status for all in-flight documents."

    def handle(self, *args, **options):
        pending = Document.objects.filter(
            parse_status__in=[ParseStatus.QUEUED, ParseStatus.RUNNING]
        ).exclude(job_id="")
        updated = 0
        for document in pending:
            try:
                services.refresh_document(document)
            except services.WorkerError as exc:
                self.stderr.write(f"document {document.pk}: {exc}")
                continue
            updated += 1
        self.stdout.write(self.style.SUCCESS(f"Checked {updated} document(s)."))
