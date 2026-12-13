"""Views for ApprovalDesk.

Every view enforces permissions with an explicit object-level check (see
``approvals.permissions``) rather than relying on templates hiding controls.
"""

import csv
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts import roles
from config.ratelimit import rate_limit

from . import permissions, querysets, services
from .forms import DocumentForm, RequestForm
from .models import AuditLog, Document, Request, RequestStatus


def home(request):
    if request.user.is_authenticated:
        return redirect("approvals:my_requests")
    return redirect("login")


def _is_naive(request):
    # ?naive=1 reproduces the original N+1 implementation for the before/after demo.
    return request.GET.get("naive") == "1"


@login_required
def my_requests(request):
    qs = querysets.my_requests_queryset(request.user, naive=_is_naive(request))
    return render(
        request, "approvals/my_requests.html", {"requests": qs, "naive": _is_naive(request)}
    )


@login_required
def request_create(request):
    if not permissions.can_create_request(request.user):
        raise PermissionDenied("Your role cannot create requests.")
    if request.method == "POST":
        form = RequestForm(request.POST, user=request.user)
        if form.is_valid():
            req = form.save(commit=False)
            req.requester = request.user
            req.save()
            services.log_action(req, request.user, AuditLog.Action.CREATED, to_status=req.status)
            messages.success(request, "Draft created. Upload documents, then submit it.")
            return redirect("approvals:request_detail", pk=req.pk)
    else:
        form = RequestForm(user=request.user)
    return render(request, "approvals/request_form.html", {"form": form, "mode": "create"})


@login_required
def request_edit(request, pk):
    req = get_object_or_404(Request, pk=pk)
    if not permissions.can_edit_request(request.user, req):
        raise PermissionDenied("You cannot edit this request.")
    if request.method == "POST":
        form = RequestForm(request.POST, instance=req, user=request.user)
        if form.is_valid():
            form.save()
            services.log_action(req, request.user, AuditLog.Action.EDITED, detail="Draft updated")
            messages.success(request, "Draft saved.")
            return redirect("approvals:request_detail", pk=req.pk)
    else:
        form = RequestForm(instance=req, user=request.user)
    return render(
        request, "approvals/request_form.html", {"form": form, "mode": "edit", "req": req}
    )


@login_required
def request_detail(request, pk):
    req = get_object_or_404(Request.objects.select_related("requester", "department"), pk=pk)
    if not permissions.can_view_request(request.user, req):
        raise PermissionDenied("You cannot view this request.")
    documents = req.documents.all()
    audit_logs = (
        req.audit_logs.select_related("actor")
        if permissions.can_view_audit(request.user, req)
        else []
    )
    context = {
        "req": req,
        "documents": documents,
        "audit_logs": audit_logs,
        "document_form": DocumentForm(),
        "can_edit": permissions.can_edit_request(request.user, req),
        "can_submit": permissions.can_submit_request(request.user, req),
        "can_decide": permissions.can_decide(request.user, req),
    }
    return render(request, "approvals/request_detail.html", context)


@login_required
@require_POST
def request_submit(request, pk):
    req = get_object_or_404(Request, pk=pk)
    if not permissions.can_submit_request(request.user, req):
        raise PermissionDenied("You cannot submit this request.")
    services.transition(req, request.user, RequestStatus.SUBMITTED, AuditLog.Action.SUBMITTED)
    messages.success(request, "Request submitted for approval.")
    return redirect("approvals:request_detail", pk=req.pk)


@login_required
@rate_limit("upload", "RATELIMIT_UPLOAD")
@require_POST
def request_upload(request, pk):
    req = get_object_or_404(Request, pk=pk)
    if not permissions.can_edit_request(request.user, req):
        raise PermissionDenied("You cannot add documents to this request.")
    form = DocumentForm(request.POST, request.FILES)
    if form.is_valid():
        document = form.save(commit=False)
        document.request = req
        document.original_name = request.FILES["file"].name
        document.save()
        services.log_action(
            req, request.user, AuditLog.Action.DOCUMENT_UPLOADED, detail=document.original_name
        )
        if services.process_document(document):
            messages.success(request, "Document uploaded and queued for parsing.")
        else:
            messages.warning(request, "Document uploaded, but the parser worker was unavailable.")
    else:
        messages.error(request, f"Upload rejected: {form.errors.as_text()}")
    return redirect("approvals:request_detail", pk=req.pk)


@login_required
@require_POST
def document_process(request, pk, doc_pk):
    req = get_object_or_404(Request, pk=pk)
    if not permissions.can_edit_request(request.user, req):
        raise PermissionDenied("You cannot process documents for this request.")
    document = get_object_or_404(Document, pk=doc_pk, request=req)
    if services.process_document(document):
        messages.success(request, "Re-sent to the parser worker.")
    else:
        messages.warning(request, "Parser worker unavailable.")
    return redirect("approvals:request_detail", pk=req.pk)


@login_required
@require_POST
def document_refresh(request, pk, doc_pk):
    req = get_object_or_404(Request, pk=pk)
    if not permissions.can_view_request(request.user, req):
        raise PermissionDenied("You cannot view this request.")
    document = get_object_or_404(Document, pk=doc_pk, request=req)
    try:
        done = services.refresh_document(document)
    except services.WorkerError as exc:
        messages.warning(request, f"Could not refresh job status: {exc}")
    else:
        if done:
            services.log_action(
                req, request.user, AuditLog.Action.DOCUMENT_PARSED, detail=document.original_name
            )
            messages.success(request, "Parsed result attached.")
        else:
            messages.info(request, f"Job still {document.get_parse_status_display().lower()}.")
    return redirect("approvals:request_detail", pk=req.pk)


@login_required
def approval_queue(request):
    if not (roles.is_approver(request.user) or roles.is_admin(request.user)):
        raise PermissionDenied("Only approvers and admins have an approval queue.")
    qs = querysets.queue_queryset(request.user, naive=_is_naive(request))
    return render(request, "approvals/queue.html", {"requests": qs, "naive": _is_naive(request)})


@login_required
@require_POST
def request_decision(request, pk):
    req = get_object_or_404(Request, pk=pk)
    if not permissions.can_decide(request.user, req):
        raise PermissionDenied("You cannot decide on this request.")
    decision = request.POST.get("decision")
    if decision == "approve":
        services.transition(req, request.user, RequestStatus.APPROVED, AuditLog.Action.APPROVED)
        messages.success(request, "Request approved.")
    elif decision == "reject":
        reason = (request.POST.get("reason") or "").strip()[:255]
        services.transition(
            req, request.user, RequestStatus.REJECTED, AuditLog.Action.REJECTED, detail=reason
        )
        messages.success(request, "Request rejected.")
    else:
        messages.error(request, "Unknown decision.")
    return redirect("approvals:request_detail", pk=req.pk)


def _report_rows(year, month, department_id=None):
    qs = Request.objects.filter(
        status=RequestStatus.APPROVED,
        created_at__year=year,
        created_at__month=month,
    )
    if department_id:
        qs = qs.filter(department_id=department_id)
    return list(
        qs.values("department__name")
        .annotate(count=Count("id"), total=Sum("amount"))
        .order_by("department__name")
    )


@login_required
def monthly_report(request):
    today = timezone.localdate()
    year = int(request.GET.get("year", today.year))
    month = int(request.GET.get("month", today.month))

    department_id = None
    department_label = "All departments"
    if not roles.is_admin(request.user):
        department_id = request.user.department_id
        department_label = (
            request.user.department.name if request.user.department else "No department"
        )

    cache_key = f"report:{year}:{month}:{department_id or 'all'}"
    rows = cache.get(cache_key)
    if rows is None:
        rows = _report_rows(year, month, department_id)
        cache.set(cache_key, rows, timeout=60)  # short TTL

    total = sum((row["total"] or 0) for row in rows)
    return render(
        request,
        "approvals/report.html",
        {
            "rows": rows,
            "year": year,
            "month": month,
            "month_name": date(year, month, 1).strftime("%B"),
            "department_label": department_label,
            "total": total,
        },
    )


@login_required
def report_csv(request):
    today = timezone.localdate()
    year = int(request.GET.get("year", today.year))
    month = int(request.GET.get("month", today.month))
    department_id = None if roles.is_admin(request.user) else request.user.department_id
    rows = _report_rows(year, month, department_id)

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="approvals-{year}-{month:02d}.csv"'
    writer = csv.writer(response)
    writer.writerow(["department", "approved_requests", "total_amount"])
    for row in rows:
        writer.writerow([row["department__name"], row["count"], row["total"] or 0])
    return response


@login_required
def audit_list(request):
    if roles.is_admin(request.user):
        qs = AuditLog.objects.all()
    elif roles.is_approver(request.user):
        qs = AuditLog.objects.filter(request__department=request.user.department)
    else:
        qs = AuditLog.objects.filter(request__requester=request.user)
    qs = qs.select_related("actor", "request")[:200]
    return render(request, "approvals/audit_list.html", {"logs": qs})
