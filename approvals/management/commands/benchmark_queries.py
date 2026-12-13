"""Measure the N+1 approval queue: naive vs optimised.

Seeds ``--requests`` requests (default 120), then counts the queries and time
each variant needs to render the queue. Run:

    python manage.py benchmark_queries --requests 120
"""

import time

from django.core.management.base import BaseCommand
from django.db import connection, reset_queries
from django.test.utils import CaptureQueriesContext

from accounts import roles
from approvals import querysets
from approvals.models import Request, RequestStatus


class Command(BaseCommand):
    help = "Compare query counts and timing for the naive vs optimised queue."

    def add_arguments(self, parser):
        parser.add_argument("--requests", type=int, default=120)
        parser.add_argument(
            "--department", default=None, help="Department name to scope the queue."
        )

    def handle(self, *args, **options):
        from accounts.models import Department

        department = (
            Department.objects.filter(name=options["department"]).first()
            if options["department"]
            else Department.objects.first()
        )
        if department is None:
            self.stderr.write("No departments found. Run `manage.py seed_demo` first.")
            return

        approver = (
            department.members.filter(groups__name=roles.APPROVER).first()
            or department.members.filter(is_superuser=True).first()
        )
        if approver is None:
            self.stderr.write("No approver in that department. Run `manage.py seed_demo` first.")
            return

        # Make sure there is enough work in the queue.
        existing = Request.objects.filter(
            department=department,
            status__in=[RequestStatus.SUBMITTED, RequestStatus.UNDER_REVIEW],
        ).count()
        if existing < options["requests"]:
            self._top_up(approver, department, options["requests"] - existing)

        self.stdout.write(f"Queue rows for {department.name}: ", ending="")
        self.stdout.write(
            str(
                Request.objects.filter(
                    department=department,
                    status__in=[RequestStatus.SUBMITTED, RequestStatus.UNDER_REVIEW],
                ).count()
            )
        )

        naive = self._measure(approver, naive=True)
        fixed = self._measure(approver, naive=False)

        self.stdout.write(self.style.SUCCESS("\n| Variant | Queries | Time (ms) |"))
        self.stdout.write("| --- | --- | --- |")
        self.stdout.write(f"| Naive | {naive[0]} | {naive[1]:.1f} |")
        self.stdout.write(f"| Optimised | {fixed[0]} | {fixed[1]:.1f} |")

    def _top_up(self, approver, department, count):
        for index in range(count):
            Request.objects.create(
                requester=approver,
                department=department,
                title=f"Bench request {index}",
                amount="123.45",
                status=RequestStatus.SUBMITTED,
            )

    def _measure(self, user, naive):
        qs = querysets.queue_queryset(user, naive=naive)
        # Force a clean query log and a cold queryset.
        reset_queries()
        with CaptureQueriesContext(connection) as captured:
            start = time.perf_counter()
            rows = list(qs)
            for req in rows:
                # Simulate what the template touches per row.
                str(req.requester.username)
                str(req.department.name)
                len(list(req.documents.all()))
            elapsed = (time.perf_counter() - start) * 1000
        return len(captured.captured_queries), elapsed
