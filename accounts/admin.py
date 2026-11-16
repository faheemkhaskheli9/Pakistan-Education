from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "first_name", "role", "phone", "district", "preferred_language")
    list_filter = ("role", "preferred_language", "is_staff")
    fieldsets = UserAdmin.fieldsets + (
        ("Platform", {"fields": ("role", "phone", "district", "preferred_language")}),
    )
