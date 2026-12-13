from django.urls import path

from . import views

app_name = "approvals"

urlpatterns = [
    path("", views.home, name="home"),
    path("requests/", views.my_requests, name="my_requests"),
    path("requests/new/", views.request_create, name="request_create"),
    path("requests/<int:pk>/", views.request_detail, name="request_detail"),
    path("requests/<int:pk>/edit/", views.request_edit, name="request_edit"),
    path("requests/<int:pk>/submit/", views.request_submit, name="request_submit"),
    path("requests/<int:pk>/upload/", views.request_upload, name="request_upload"),
    path(
        "requests/<int:pk>/documents/<int:doc_pk>/process/",
        views.document_process,
        name="document_process",
    ),
    path(
        "requests/<int:pk>/documents/<int:doc_pk>/refresh/",
        views.document_refresh,
        name="document_refresh",
    ),
    path("queue/", views.approval_queue, name="approval_queue"),
    path("requests/<int:pk>/decision/", views.request_decision, name="request_decision"),
    path("reports/monthly/", views.monthly_report, name="monthly_report"),
    path("reports/monthly.csv", views.report_csv, name="report_csv"),
    path("audit/", views.audit_list, name="audit_list"),
]
