import os

from django import forms
from django.conf import settings

from .models import Document, Request


class RequestForm(forms.ModelForm):
    class Meta:
        model = Request
        fields = ["title", "request_type", "amount", "department"]
        widgets = {
            "title": forms.TextInput(attrs={"autocomplete": "off"}),
            "amount": forms.NumberInput(attrs={"step": "0.01", "min": "0"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        # Default the department to the requester's own department.
        if user is not None and not self.instance.pk:
            self.fields["department"].initial = user.department_id
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")
        # Every input needs a visible label (accessibility: WCAG 3.3.2).
        self.fields["title"].widget.attrs["aria-describedby"] = "id_title_help"
        self.fields["amount"].widget.attrs["inputmode"] = "decimal"


class DocumentForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = ["file"]

    def clean_file(self):
        upload = self.cleaned_data["file"]
        name = upload.name or ""
        ext = os.path.splitext(name)[1].lower()

        allowed_ext = [e.lower() for e in settings.ALLOWED_UPLOAD_EXTENSIONS]
        if ext not in allowed_ext:
            raise forms.ValidationError(
                f"Unsupported file type '{ext or 'unknown'}'. Allowed: {', '.join(allowed_ext)}."
            )

        max_size = settings.MAX_UPLOAD_SIZE
        if upload.size > max_size:
            raise forms.ValidationError(
                f"File is too large ({upload.size} bytes). Maximum is {max_size} bytes."
            )

        # Content-type check: reject an obvious mismatch between extension and
        # the declared content type. Clients that omit it are allowed through
        # (the extension check above still applies).
        allowed_types = {
            ".csv": {"text/csv", "application/csv", "application/vnd.ms-excel", "text/plain"},
            ".pdf": {"application/pdf"},
            ".txt": {"text/plain"},
        }
        declared = (getattr(upload, "content_type", "") or "").split(";")[0].strip().lower()
        if declared and declared not in allowed_types.get(ext, set()):
            raise forms.ValidationError(f"Content type '{declared}' does not match '{ext}'.")
        return upload
