from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import Department, User


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "department", "is_staff", "is_superuser")
    list_filter = ("department", "is_staff", "is_superuser", "groups")
    fieldsets = BaseUserAdmin.fieldsets + (("ApprovalDesk", {"fields": ("department",)}),)
    add_fieldsets = BaseUserAdmin.add_fieldsets + (("ApprovalDesk", {"fields": ("department",)}),)
