from django.conf import settings
from django.db import models


class RequestStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Submitted"
    UNDER_REVIEW = "under_review", "Under Review"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class RequestType(models.TextChoices):
    VENDOR_INVOICE = "vendor_invoice", "Vendor invoice"
    EXPENSE_CLAIM = "expense_claim", "Expense claim"
    LEAVE_REQUEST = "leave_request", "Leave request"


class ParseStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    QUEUED = "queued", "Queued"
    RUNNING = "running", "Running"
    DONE = "done", "Done"
    ERROR = "error", "Error"


class Request(models.Model):
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="requests",
    )
    department = models.ForeignKey(
        "accounts.Department",
        on_delete=models.PROTECT,
        related_name="requests",
    )
    title = models.CharField(max_length=200)
    request_type = models.CharField(
        max_length=32,
        choices=RequestType.choices,
        default=RequestType.VENDOR_INVOICE,
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    status = models.CharField(
        max_length=16,
        choices=RequestStatus.choices,
        default=RequestStatus.DRAFT,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            # Approval queue filter: department + status, ordered by recency.
            models.Index(fields=["department", "status", "-created_at"]),
            models.Index(fields=["status", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.title} ({self.get_status_display()})"

    @property
    def is_editable(self):
        return self.status == RequestStatus.DRAFT


class Document(models.Model):
    request = models.ForeignKey(Request, on_delete=models.CASCADE, related_name="documents")
    file = models.FileField(upload_to="documents/%Y/%m/")
    original_name = models.CharField(max_length=255, blank=True)
    parse_status = models.CharField(
        max_length=16,
        choices=ParseStatus.choices,
        default=ParseStatus.PENDING,
        db_index=True,
    )
    parsed_data = models.JSONField(null=True, blank=True)
    job_id = models.CharField(max_length=64, blank=True, default="")
    error = models.TextField(blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.original_name or self.file.name


class AuditLog(models.Model):
    class Action(models.TextChoices):
        CREATED = "created", "Created"
        EDITED = "edited", "Edited"
        SUBMITTED = "submitted", "Submitted"
        UNDER_REVIEW = "under_review", "Moved to review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        DOCUMENT_UPLOADED = "document_uploaded", "Document uploaded"
        DOCUMENT_PARSED = "document_parsed", "Document parsed"

    request = models.ForeignKey(Request, on_delete=models.CASCADE, related_name="audit_logs")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_logs",
    )
    action = models.CharField(max_length=32, choices=Action.choices)
    from_status = models.CharField(max_length=16, blank=True, default="")
    to_status = models.CharField(max_length=16, blank=True, default="")
    detail = models.CharField(max_length=255, blank=True, default="")
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]
        indexes = [models.Index(fields=["request", "-timestamp"])]

    def __str__(self):
        return f"#{self.request_id} {self.action} -> {self.to_status}"
