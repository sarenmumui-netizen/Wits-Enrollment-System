from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet
from django.contrib.auth.admin import UserAdmin

from .forms import ProfilePhotoForm
from .sample_ledger_v1 import STAFF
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

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change or obj.role != User.Role.STUDENT or obj.is_staff or obj.is_superuser:
            return
        profile = getattr(obj, "student_profile", None)
        if not profile or not profile.use_sample_records:
            return
        # A deliberate name edit supersedes a stale alias. An unchanged save
        # can reconcile an earlier edit on a dedicated classroom login.
        edited = {"first_name", "last_name"}.intersection(form.changed_data)
        if edited or (not form.changed_data and profile.sample_only and obj.get_full_name()):
            profile.sample_display_name = obj.get_full_name()
            profile.save(update_fields=["sample_display_name"])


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
    list_display = ("student", "is_sample", "semester", "status", "payment_completed")
    list_filter = ("is_sample", "academic_year", "semester", "status", "payment_completed", "student__program", "year_level")
    search_fields = ("student__student_number", "student__user__first_name", "student__user__last_name")
    inlines = (AssignmentInline,)

    def get_readonly_fields(self, request, obj=None):
        return ("student", "is_sample", "academic_year", "semester") if obj else ()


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


class RecordsAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return request.user.can_manage_grades and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        return request.user.can_manage_grades and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return request.user.can_manage_grades and super().has_delete_permission(request, obj)

    def has_view_permission(self, request, obj=None):
        return request.user.can_manage_grades and super().has_view_permission(request, obj)


@admin.register(Grade)
class GradeAdmin(RecordsAdmin):
    list_display = ("student_number", "subject_code", "semester", "prelim", "midterm",
                    "prefinal", "final", "final_grade", "status")
    list_filter = ("enrollment_subject__enrollment__is_sample", "enrollment_subject__enrollment__academic_year",
                   "enrollment_subject__enrollment__semester", "status",
                   "enrollment_subject__enrollment__student__program", "enrollment_subject__enrollment__year_level")
    search_fields = ("enrollment_subject__enrollment__student__student_number",
                     "enrollment_subject__section__subject__code")
    autocomplete_fields = ("enrollment_subject",)
    fields = ("enrollment_subject", "prelim", "midterm", "prefinal", "final", "final_grade", "status", "remarks")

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


class StudentProfileAdminForm(ProfilePhotoForm):
    def clean_sample_display_name(self):
        name = " ".join(self.cleaned_data["sample_display_name"].split())
        if name and "sample_display_name" in self.changed_data and self.instance.sample_only:
            first, _, last = name.partition(" ")
            if max(len(first), len(last)) > 150:
                raise ValidationError("Edit long or compound names using the separate name fields under Users.")
        return name


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    form = StudentProfileAdminForm
    readonly_fields = ("age",)
    list_display = ("student_number", "full_name", "use_sample_records", "program", "year_level", "section")
    list_select_related = ("user", "program")
    search_fields = ("student_number", "sample_display_name", "user__username", "user__first_name", "user__last_name")
    list_filter = ("use_sample_records", "program", "year_level")

    @admin.display(description="Full Name")
    def full_name(self, obj):
        return obj.display_name

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if obj and obj.use_sample_records:
            fields += ("user", "student_number", "use_sample_records")
        if not (obj and obj.use_sample_records and request.user.can_manage_grades):
            fields += ("sample_display_name",)
        return fields

    def save_model(self, request, obj, form, change):
        if (change and "sample_display_name" in form.changed_data
                and obj.sample_display_name and obj.sample_only and request.user.has_perm("portal.change_user")):
            first, _, last = obj.sample_display_name.partition(" ")
            obj.user.first_name, obj.user.last_name = first, last
            obj.user.save(update_fields=["first_name", "last_name"])
        if change and form.changed_data == ["sample_display_name"]:
            obj.save(update_fields=["sample_display_name"])
            return
        super().save_model(request, obj, form, change)


admin.site.register([
    FacultyProfile, Prerequisite,
    Notification, FacultyEvaluation,
])


@admin.register(StudentLedger)
class LedgerAdmin(RecordsAdmin):
    list_display = ("student", "is_sample", "semester", "balance")
    readonly_fields = ("balance",)
    list_filter = ("is_sample", "academic_year", "semester", "student__program", "student__year_level")
    search_fields = ("student__student_number", "student__user__first_name", "student__user__last_name")

    def get_readonly_fields(self, request, obj=None):
        return ("student", "is_sample", "academic_year", "semester", "balance") if obj else ()


class TransactionForm(forms.ModelForm):
    class Meta:
        model = Transaction
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        names = list(STAFF)
        if self.instance.pk and self.instance.processed_by not in names:
            names.append(self.instance.processed_by)
        self.fields["processed_by"] = forms.ChoiceField(choices=[(name, name) for name in names])
        if not self.instance.pk or self.instance.category:
            self.fields["category"].required = True

    def clean_reference_number(self):
        value = self.cleaned_data["reference_number"]
        if value and value != self.instance.reference_number:
            value = value.upper()
            if not value.startswith("PT-") or not value[3:].replace("-", "").isalnum():
                raise forms.ValidationError("Use an internal PT- reference or leave this blank.")
        return value


@admin.register(Transaction)
class TransactionAdmin(RecordsAdmin):
    form = TransactionForm
    list_display = ("ledger", "transaction_date", "posted_date", "category", "details",
                    "reference_number", "debit", "credit", "processed_by")
    list_filter = ("category", "processed_by") + tuple("ledger__" + field for field in LedgerAdmin.list_filter)
    search_fields = ("reference_number", "details", "processed_by") + tuple(
        "ledger__" + field for field in LedgerAdmin.search_fields
    )
    autocomplete_fields = ("ledger",)
