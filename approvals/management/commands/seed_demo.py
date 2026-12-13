"""Seed demo data: departments, role groups, users and requests.

Deterministic (fixed random seed) so screenshots and the benchmark are
reproducible. Run: ``python manage.py seed_demo --requests 120``.
"""

import random
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import Department
from accounts.roles import APPROVER, REQUESTER, ensure_groups
from approvals.models import AuditLog, Document, ParseStatus, Request, RequestStatus, RequestType

DEMO_PASSWORD = "demo-pass-1234"
DEPARTMENTS = ["Finance", "Procurement", "Human Resources"]
VENDORS = ["Acme Ltd", "Globex", "Initech", "Umbrella", "Soylent"]


def _invoice_csv(vendor, amount):
    return (f"vendor,amount,currency\n{vendor},{amount},USD\n{vendor},{amount},USD\n").encode()


class Command(BaseCommand):
    help = "Populate the database with demo departments, users and requests."

    def add_arguments(self, parser):
        parser.add_argument("--requests", type=int, default=30)
        parser.add_argument(
            "--reset", action="store_true", help="Delete existing demo users/requests first."
        )

    @transaction.atomic
    def handle(self, *args, **options):
        random.seed(1234)
        User = get_user_model()
        groups = ensure_groups()

        departments = {name: Department.objects.get_or_create(name=name)[0] for name in DEPARTMENTS}

        if options["reset"]:
            Request.objects.all().delete()

        def make_user(username, department, role, is_staff=False, is_superuser=False):
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "department": department,
                    "is_staff": is_staff,
                    "is_superuser": is_superuser,
                },
            )
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save()
            user.department = department
            user.is_staff = is_staff or user.is_staff
            user.is_superuser = is_superuser or user.is_superuser
            user.save()
            if role:
                user.groups.add(groups[role])
            return user

        make_user("admin", departments["Finance"], None, is_staff=True, is_superuser=True)
        approvers = [
            make_user("approver_finance", departments["Finance"], APPROVER),
            make_user("approver_procurement", departments["Procurement"], APPROVER),
        ]
        requesters = [
            make_user("requester_finance", departments["Finance"], REQUESTER),
            make_user("requester_hr", departments["Human Resources"], REQUESTER),
            make_user("requester_procurement", departments["Procurement"], REQUESTER),
        ]

        statuses = [
            RequestStatus.DRAFT,
            RequestStatus.SUBMITTED,
            RequestStatus.SUBMITTED,
            RequestStatus.UNDER_REVIEW,
            RequestStatus.APPROVED,
            RequestStatus.APPROVED,
            RequestStatus.REJECTED,
        ]

        created_count = 0
        for index in range(options["requests"]):
            requester = random.choice(requesters)
            status = random.choice(statuses)
            req = Request.objects.create(
                requester=requester,
                department=requester.department,
                title=f"Demo request {index + 1}",
                request_type=random.choice(list(RequestType)),
                amount=Decimal(random.randrange(50, 5000)) / Decimal("1"),
                status=status,
            )
            AuditLog.objects.create(
                request=req,
                actor=requester,
                action=AuditLog.Action.CREATED,
                to_status=RequestStatus.DRAFT,
            )
            if status != RequestStatus.DRAFT:
                AuditLog.objects.create(
                    request=req,
                    actor=requester,
                    action=AuditLog.Action.SUBMITTED,
                    from_status=RequestStatus.DRAFT,
                    to_status=RequestStatus.SUBMITTED,
                )
            if status in {
                RequestStatus.APPROVED,
                RequestStatus.REJECTED,
                RequestStatus.UNDER_REVIEW,
            }:
                approver = next(
                    (a for a in approvers if a.department_id == req.department_id),
                    approvers[0],
                )
                action = {
                    RequestStatus.APPROVED: AuditLog.Action.APPROVED,
                    RequestStatus.REJECTED: AuditLog.Action.REJECTED,
                    RequestStatus.UNDER_REVIEW: AuditLog.Action.UNDER_REVIEW,
                }[status]
                AuditLog.objects.create(
                    request=req,
                    actor=approver,
                    action=action,
                    from_status=RequestStatus.SUBMITTED,
                    to_status=status,
                )

            if index % 2 == 0:
                vendor = random.choice(VENDORS)
                doc = Document(request=req, original_name=f"invoice-{index + 1}.csv")
                doc.file.save(
                    f"invoice-{index + 1}.csv",
                    ContentFile(_invoice_csv(vendor, random.randrange(100, 900))),
                    save=False,
                )
                doc.parse_status = ParseStatus.DONE
                doc.parsed_data = {"rows": 2, "total_amount": str(random.randrange(200, 1800))}
                doc.save()
            created_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {created_count} requests across {len(departments)} departments. "
                f"Login with admin / {DEMO_PASSWORD}, requester_finance / {DEMO_PASSWORD}, "
                f"approver_finance / {DEMO_PASSWORD}."
            )
        )
