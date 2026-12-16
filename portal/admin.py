from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet
from django.contrib.auth.admin import UserAdmin

from .models import (
    AcademicYear, Announcement, ClassSchedule, Enrollment, EnrollmentSubject,
    FacultyEvaluation, FacultyProfile, Grade, Notification, Prerequisite,
    Program, Section, Semester, StudentLedger, StudentProfile, Subject,
    Transaction, User,
)


admin.site.site_header = "Unofficial enrollment demo administration"
admin.site.site_title = "Local demo admin"
admin.site.index_title = "Sample records"


@admin.register(User)
class PortalUserAdmin(UserAdmin):
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Demo account", {"fields": ("email", "first_name", "last_name", "role")}),
    )
    fieldsets = UserAdmin.fieldsets + (("Portal access", {"fields": ("role",)}),)
    list_display = ("username", "email", "first_name", "last_name", "role", "is_staff")
    list_filter = ("role", "is_staff", "is_active")


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "published_at", "is_active")
    list_filter = ("category", "is_active")
    search_fields = ("title", "body")

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.is_active:
            for user in User.objects.filter(is_active=True).iterator():
                Notification.objects.update_or_create(
                    user=user,
                    announcement=obj,
                    defaults={"title": obj.title, "body": obj.body, "is_read": False},
                )


@admin.register(ClassSchedule)
class ClassScheduleAdmin(admin.ModelAdmin):
    list_display = ("section", "day", "starts_at", "ends_at", "room")
    list_filter = ("day", "session_type")

    def save_model(self, request, obj, form, change):
        previous = ClassSchedule.objects.filter(pk=obj.pk).first() if change else None
        super().save_model(request, obj, form, change)
        if previous and any(
            getattr(previous, field) != getattr(obj, field)
            for field in ("section_id", "day", "starts_at", "ends_at", "room")
        ):
            section_ids = {previous.section_id, obj.section_id}
            user_ids = EnrollmentSubject.objects.filter(
                section_id__in=section_ids
            ).values_list("enrollment__student__user_id", flat=True).distinct()
            for user_id in user_ids:
                Notification.objects.create(
                    user_id=user_id,
                    title="Class schedule changed",
                    body=f"The class schedule for {obj.section.subject.code} has been updated. Please review your plotted schedule.",
                )


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ("code", "title", "lecture_units", "laboratory_units", "total_units")
    search_fields = ("code", "title", "description")
    list_filter = ("program", "year_level", "semester")


@admin.register(AcademicYear)
class YearAdmin(admin.ModelAdmin):
    list_display = ("label", "starts_on", "ends_on", "is_current")


@admin.register(Semester)
class SemesterAdmin(admin.ModelAdmin):
    list_display = ("term", "academic_year", "starts_on", "ends_on", "is_current")
    list_filter = ("academic_year", "is_current")

    def get_readonly_fields(self, request, obj=None):
        if obj and (obj.section_set.exists() or obj.enrollment_set.exists()):
            return ("academic_year", "term")
        return ()


@admin.register(Section)
class SectionAdmin(admin.ModelAdmin):
    list_display = ("code", "subject", "semester", "faculty", "capacity")
    list_filter = ("academic_year", "semester")
    search_fields = ("code", "subject__code", "subject__title")
    list_select_related = ("subject", "semester__academic_year", "faculty")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "faculty":
            kwargs["queryset"] = User.objects.filter(role=User.Role.FACULTY)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class AssignmentFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        seen = set()
        # Existing rows are read-only. Model validation checks for duplicates
        # against saved assignments, while this catches two new sections.
        for form in self.extra_forms:
            section = form.cleaned_data.get("section")
            if not section:
                continue
            if section.semester_id != self.instance.semester_id:
                raise ValidationError("Choose sections from the enrollment semester.")
            if section.subject_id in seen:
                raise ValidationError("Select only one section per subject.")
            seen.add(section.subject_id)


class AssignmentInline(admin.TabularInline):
    formset = AssignmentFormSet
    model = EnrollmentSubject
    extra = 1
    autocomplete_fields = ("section",)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("section__subject", "enrollment__student")

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class EnrollmentAdminForm(forms.ModelForm):
    status = forms.ChoiceField(choices=[
        (value, value.label) for value in (
            Enrollment.Status.PENDING, Enrollment.Status.DRAFT, Enrollment.Status.OFFICIAL,
        )
    ])

    class Meta:
        model = Enrollment
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Keep intermediate assessment states intact on unrelated admin edits.
        if self.instance.status in (Enrollment.Status.ASSESSED, Enrollment.Status.PAID):
            self.initial["status"] = Enrollment.Status.DRAFT

    def clean_status(self):
        if self.instance.pk and "status" not in self.changed_data:
            return self.instance.status
        return self.cleaned_data["status"]


@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    form = EnrollmentAdminForm
    list_display = ("student", "semester", "status", "payment_completed")
    list_filter = ("academic_year", "semester", "status", "payment_completed")
    search_fields = ("student__student_number", "student__user__last_name")
    inlines = (AssignmentInline,)

    def get_readonly_fields(self, request, obj=None):
        return ("student", "academic_year", "semester") if obj else ()


@admin.register(EnrollmentSubject)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = ("enrollment", "section")
    search_fields = ("enrollment__student__student_number", "section__subject__code")
    list_filter = ("enrollment__academic_year", "enrollment__semester")
    autocomplete_fields = ("enrollment", "section")

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            "enrollment__student__user", "enrollment__semester__academic_year",
            "section__subject", "section__semester__academic_year",
        )

    def get_readonly_fields(self, request, obj=None):
        return ("enrollment", "section") if obj else ()


@admin.register(Grade)
class GradeAdmin(admin.ModelAdmin):
    list_display = ("student_number", "subject_code", "semester", "prelim", "midterm",
                    "prefinal", "final", "final_grade", "status")
    list_filter = ("enrollment_subject__enrollment__academic_year",
                   "enrollment_subject__enrollment__semester", "status")
    search_fields = ("enrollment_subject__enrollment__student__student_number",
                     "enrollment_subject__section__subject__code")
    autocomplete_fields = ("enrollment_subject",)
    fields = ("enrollment_subject", "prelim", "midterm", "prefinal", "final", "final_grade", "status")

    def get_fields(self, request, obj=None):
        if obj and obj.legacy_percentages:
            return self.fields + ("legacy_percentages",)
        return self.fields
    list_select_related = ("enrollment_subject__enrollment__student",
                           "enrollment_subject__section__subject",
                           "enrollment_subject__section__semester__academic_year")

    def student_number(self, obj):
        return obj.enrollment_subject.enrollment.student.student_number

    def subject_code(self, obj):
        return obj.enrollment_subject.section.subject.code

    def semester(self, obj):
        return obj.enrollment_subject.section.semester

    def get_readonly_fields(self, request, obj=None):
        return ("legacy_percentages", "status") + (("enrollment_subject",) if obj else ())

    def has_add_permission(self, request):
        return request.user.can_manage_grades and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        return request.user.can_manage_grades and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return request.user.can_manage_grades and super().has_delete_permission(request, obj)

    def has_view_permission(self, request, obj=None):
        return request.user.can_manage_grades and super().has_view_permission(request, obj)

    def save_model(self, request, obj, form, change):
        obj.professor = obj.enrollment_subject.section.faculty
        super().save_model(request, obj, form, change)
        Notification.objects.create(
            user=obj.enrollment_subject.enrollment.student.user, title="Grade availability",
            body=f"{obj.enrollment_subject.section.subject.code} grade updated: {obj.status}.",
        )


@admin.register(Program)
class ProgramAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "maximum_units")
    search_fields = ("code", "name")


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ("student_number", "user", "program", "year_level", "section")
    search_fields = ("student_number", "user__username", "user__last_name")
    list_filter = ("program", "year_level")


admin.site.register([
    FacultyProfile, Prerequisite, StudentLedger,
    Transaction, Notification, FacultyEvaluation,
])
