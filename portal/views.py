from decimal import Decimal
from decimal import ROUND_HALF_UP

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.views.decorators.cache import never_cache
from django.utils import timezone

from .forms import EvaluationForm, LoginForm, ProfileForm
from .models import (
    AcademicYear, Announcement, ClassSchedule, Enrollment, EnrollmentSubject,
    FacultyEvaluation, Grade, Notification, Section, Semester,
    StudentProfile, Subject, User,
)


def _role(user, *roles):
    if user.role not in roles:
        raise PermissionDenied("You do not have permission to access this page.")


def _student(request):
    user = request.user
    if user.role != User.Role.STUDENT:
        raise PermissionDenied("Student access is required.")
    return get_object_or_404(StudentProfile.objects.select_related("user", "program"), user=user)


def _current_semester():
    return Semester.objects.select_related("academic_year").filter(is_current=True).first()


def _semester_filter(request, semesters):
    selected_year = request.GET.get("year")
    selected_term = request.GET.get("term")
    available = semesters
    if selected_year:
        available = available.filter(academic_year_id=selected_year) if selected_year.isdecimal() and len(selected_year) <= 18 else available.none()
    if selected_term:
        available = available.filter(term=selected_term)
    if selected_year or selected_term:
        semester = available.first()
    else:
        semester = semesters.filter(is_current=True).first() or _current_semester()
    years = AcademicYear.objects.filter(semesters__in=semesters).distinct().order_by("-starts_on")
    return semester, years, selected_year or (str(semester.academic_year_id) if semester else ""), selected_term or (semester.term if semester else ""), Semester.Term.choices


def _enrollment(student, semester):
    if not semester:
        return None
    enrollment, _ = Enrollment.objects.get_or_create(
        student=student, is_sample=student.use_sample_records, semester=semester, defaults={"academic_year": semester.academic_year}
    )
    return enrollment


def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = LoginForm(request.POST or None, request=request)
    if request.method == "POST" and form.is_valid():
        login(request, form.user)
        return redirect("dashboard")
    return render(request, "portal/login.html", {"form": form})


@login_required
def logout_view(request):
    if request.method != "POST":
        return redirect("dashboard")
    logout(request)
    return redirect("login")


@login_required
def dashboard(request):
    notifications = request.user.notifications.filter(is_read=False).count()
    context = {
        "announcements": Announcement.objects.filter(is_active=True)[:5],
        "unread_count": notifications,
    }
    if request.user.role == User.Role.STUDENT and hasattr(request.user, "student_profile"):
        context.update(_academic_records(request, _student(request), dashboard=True))
    return render(request, "portal/dashboard.html", context)


@login_required
@never_cache
def profile(request):
    student = _student(request)
    form = ProfileForm(instance=student)
    if request.method == "POST":
        form = ProfileForm(request.POST, request.FILES, instance=student)
        if form.is_valid():
            updated = form.save(commit=False)
            changes = set(form.changed_data).intersection(form._meta.fields)
            if updated.same_address:
                changes.update("current_" + name for name in updated.address_fields)
            if form.cleaned_data.get("no_suffix"):
                changes.add("suffix")
            if form.cleaned_data.get("photo") or form.cleaned_data.get("remove_photo"):
                changes.add("picture")
            updated.save(update_fields=changes)
            messages.success(request, "Your profile changes were saved.")
            return redirect("profile")
        messages.error(request, "Changes were not saved. Check the highlighted fields.")
    enrollment = student.portal_enrollments.select_related("semester__academic_year").order_by(
        "-semester__is_current", "-academic_year__starts_on", "-semester__term",
    ).first()
    return render(request, "portal/profile.html", {
        "student": student, "form": form, "enrollment": enrollment,
        "semester": enrollment.semester if enrollment else None, "today": timezone.localdate(),
    })


@login_required
@never_cache
def profile_picture(request):
    from django.http import Http404

    student = _student(request)
    if not student.picture:
        raise Http404
    return HttpResponse(bytes(student.picture), content_type="image/jpeg")


@login_required
def grades(request):
    student = _student(request)
    terms = []
    enrollments = student.portal_enrollments.select_related("semester__academic_year").order_by(
        "-semester__is_current", "-academic_year__starts_on", "-semester__term"
    )
    if request.GET.get("year") or request.GET.get("term"):
        selection = _semester_filter(request, Semester.objects.filter(enrollment__in=student.portal_enrollments))[0]
        enrollments = enrollments.filter(semester=selection)
    for enrollment in enrollments:
        rows = list(enrollment.enrollment_subjects.select_related(
            "section__subject", "section__faculty", "grade__professor"
        ).order_by("section__subject__code"))
        units, gwa = _grade_summary(rows)
        terms.append(dict(enrollment=enrollment, semester=enrollment.semester,
                          rows=rows, total_units=units, gwa=gwa))
    selected = terms[0] if terms else {}
    return render(request, "portal/grades.html", dict(selected, student=student, terms=terms))


def _grade_summary(rows, show_grades=True):
    total_units = weighted_total = graded_units = Decimal("0")
    for row in rows:
        units = row.section.subject.total_units
        total_units += units
        grade = getattr(row, "grade", None) if show_grades else None
        if grade and grade.final_grade is not None:
            weighted_total += units * grade.final_grade
            graded_units += units
    gwa = (weighted_total / graded_units).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if graded_units else None
    return total_units, gwa


def _academic_records(request, student, *, dashboard=False):
    show_grades = request.GET.get("show") == "1"
    semesters = Semester.objects.filter(enrollment__in=student.portal_enrollments).select_related("academic_year").distinct()
    semester, years, selected_year, selected_term, term_choices = _semester_filter(request, semesters)
    enrollment = student.portal_enrollments.filter(semester=semester).first() if semester else None
    rows = []
    if enrollment and (dashboard or show_grades):
        assignments = enrollment.enrollment_subjects.select_related("section__subject", "section__faculty").order_by("section__subject__code")
        if dashboard:
            assignments = assignments.prefetch_related("section__schedules")
        if show_grades:
            assignments = assignments.select_related("grade__professor")
        rows = list(assignments)
    total_units, gwa = _grade_summary(rows, show_grades)
    return {
        "student": student, "semesters": semesters, "semester": semester, "rows": rows, "enrollment": enrollment,
        "show_grades": show_grades, "total_units": total_units, "gwa": gwa,
        "years": years, "selected_year": selected_year, "selected_term": selected_term, "term_choices": term_choices,
    }


@login_required
def account(request):
    return _ledger_page(request, "portal/account.html")


def _ledger_page(request, template):
    student = _student(request)
    semesters = Semester.objects.filter(studentledger__in=student.portal_ledgers).select_related("academic_year").distinct()
    semester, years, selected_year, selected_term, term_choices = _semester_filter(request, semesters)
    available_terms = {}
    for option in semesters:
        available_terms.setdefault(str(option.academic_year_id), []).append(
            (option.term, option.get_term_display())
        )
    term_choices = available_terms.get(selected_year, [])
    ledger = student.portal_ledgers.filter(semester=semester).first() if semester else None
    transactions = list(ledger.transactions.all()) if ledger else []
    balance = Decimal("0")
    for row in transactions:
        balance += row.debit - row.credit
        row.running_balance = balance
    totals = {
        "tuition": sum((t.debit for t in transactions if "tuition" in (t.category or t.details).lower()), Decimal("0")),
        "miscellaneous": sum((t.debit for t in transactions if "misc" in (t.category or t.details).lower()), Decimal("0")),
        "laboratory": sum((t.debit for t in transactions if "lab" in (t.category or t.details).lower()), Decimal("0")),
        "discounts": sum((t.credit for t in transactions if not t.category and "discount" in t.details.lower()), Decimal("0")),
        "payments": sum((t.credit for t in transactions if t.category or "discount" not in t.details.lower()), Decimal("0")),
        "charges": sum((t.debit for t in transactions), Decimal("0")),
        "balance": balance,
    }
    totals["other"] = totals["charges"] - totals["tuition"] - totals["miscellaneous"] - totals["laboratory"]
    totals["credits"] = totals["payments"] + totals["discounts"]
    show_only = request.GET.get("show_only", "both")
    if show_only not in ("debit", "credit"):
        show_only = "both"
    else:
        transactions = [row for row in transactions if getattr(row, show_only) > 0]
    enrollment = student.portal_enrollments.filter(semester=semester).first()
    return render(request, template, {
        "enrollment": enrollment,
        "student": student, "semesters": semesters, "semester": semester,
        "ledger": ledger, "transactions": transactions, "totals": totals, "available_terms": available_terms,
        "years": years, "selected_year": selected_year, "selected_term": selected_term, "term_choices": term_choices,
        "show_only": show_only,
    })


@login_required
def schedule(request):
    student = _student(request)
    semesters = Semester.objects.select_related("academic_year").order_by("-academic_year__starts_on", "term")
    semesters = semesters.filter(enrollment__in=student.portal_enrollments).distinct()
    semester, years, selected_year, selected_term, term_choices = _semester_filter(request, semesters)
    enrollment = student.portal_enrollments.filter(semester=semester).first() if semester else None
    rows = list(enrollment.enrollment_subjects.select_related("section__subject", "section__faculty").prefetch_related("section__schedules") if enrollment else [])
    slots = []
    for item in rows:
        for meeting in item.section.schedules.all():
            slots.append({
                "day": meeting.day, "start": meeting.starts_at.strftime("%H:%M"),
                "end": meeting.ends_at.strftime("%H:%M"), "section": item.section,
                "subject": item.section.subject, "meeting": meeting,
            })
    conflicts = []
    for index, first in enumerate(slots):
        for second in slots[index + 1:]:
            if first["day"] == second["day"] and first["start"] < second["end"] and second["start"] < first["end"]:
                conflicts.append((first, second))
    return render(request, "portal/schedule.html", {
        "student": student, "semesters": semesters, "semester": semester,
        "rows": rows, "slots": slots, "conflicts": conflicts,
        "clusters": sorted({item.section.cluster for item in rows}), "days": ClassSchedule.Day.choices,
        "years": years, "selected_year": selected_year, "selected_term": selected_term, "term_choices": term_choices,
    })


def _curriculum_subjects(student):
    if student.use_sample_records:
        # The local BSCE catalog also contains a different curriculum.
        return Subject.objects.filter(enrollmentsubject__enrollment__in=student.portal_enrollments).distinct()
    specific = Subject.objects.filter(program=student.program)
    return specific if specific.exists() else Subject.objects.filter(program__isnull=True)


@login_required
def enrollment_page(request):
    student = _student(request)
    semester = _current_semester()
    enrollment = _enrollment(student, semester)
    subjects = Section.objects.filter(semester=semester, subject__in=_curriculum_subjects(student)).select_related("subject", "faculty").prefetch_related("schedules") if semester else Section.objects.none()
    registered_ids = set(enrollment.enrollment_subjects.values_list("section_id", flat=True)) if enrollment else set()
    registered = enrollment.enrollment_subjects.select_related("section__subject", "grade").prefetch_related("section__schedules") if enrollment else []
    return render(request, "portal/enrollment.html", {
        "student": student, "semester": semester, "enrollment": enrollment,
        "subjects": subjects, "registered": registered, "registered_ids": registered_ids,
        "maximum_units": student.program.maximum_units,
    })


def _conflict(section_a, section_b):
    for first in section_a.schedules.all():
        for second in section_b.schedules.all():
            if first.day == second.day and first.starts_at < second.ends_at and second.starts_at < first.ends_at:
                return True
    return False


@login_required
@require_POST
def add_enrollment_subject(request, section_id):
    student = _student(request)
    section = get_object_or_404(Section.objects.select_related("subject", "semester", "academic_year"), pk=section_id)
    current_semester = _current_semester()
    if not current_semester or section.semester_id != current_semester.pk:
        messages.error(request, "Course selection is only available for the active semester.")
        return redirect("enrollment")
    if not _curriculum_subjects(student).filter(pk=section.subject_id).exists():
        messages.error(request, "This course is outside your program catalog.")
        return redirect("enrollment")
    enrollment = _enrollment(student, section.semester)
    if enrollment.status != Enrollment.Status.DRAFT:
        messages.error(request, "Course selections are locked for this enrollment.")
        return redirect("enrollment")
    section.schedules.all()
    current = list(enrollment.enrollment_subjects.select_related("section__subject").prefetch_related("section__schedules"))
    if any(item.section_id == section.pk for item in current):
        messages.error(request, "That section is already in your registered courses.")
    elif any(item.section.subject_id == section.subject_id for item in current):
        messages.error(request, "You cannot register for the same subject twice.")
    elif section.enrollment_subjects.count() >= section.capacity:
        messages.error(request, "This section is full. Please choose another section.")
    elif any(_conflict(item.section, section) for item in current):
        messages.error(request, "This section conflicts with a registered class.")
    elif enrollment.total_units + section.subject.total_units > student.program.maximum_units:
        messages.error(request, "Adding this course would exceed your maximum unit load.")
    else:
        completed = set(
            Grade.objects.filter(
                enrollment_subject__enrollment__in=student.portal_enrollments,
                status__in=["Passed", "Completed"],
            ).values_list("enrollment_subject__section__subject_id", flat=True)
        )
        missing = section.subject.prerequisites.exclude(pk__in=completed)
        if missing.exists():
            messages.error(request, "Prerequisites not yet completed: " + ", ".join(missing.values_list("code", flat=True)))
        else:
            try:
                EnrollmentSubject.objects.create(enrollment=enrollment, section=section)
                messages.success(request, f"{section.subject.code} was added to your course selection.")
            except IntegrityError:
                messages.error(request, "That section is already registered.")
    return redirect("enrollment")


@login_required
@require_POST
def remove_enrollment_subject(request, item_id):
    student = _student(request)
    item = get_object_or_404(EnrollmentSubject, pk=item_id, enrollment__in=student.portal_enrollments)
    if not item.enrollment.semester.is_current:
        messages.error(request, "Course selection is only available for the active semester.")
    elif item.enrollment.status != Enrollment.Status.DRAFT:
        messages.error(request, "Course selections are locked for this enrollment.")
    elif hasattr(item, "grade"):
        messages.error(request, "A graded course can only be removed by an administrator.")
    else:
        item.delete()
        messages.success(request, "Course removed.")
    return redirect("enrollment")


@login_required
@require_POST
def assess_enrollment(request):
    student = _student(request)
    enrollment = get_object_or_404(student.portal_enrollments, pk=request.POST.get("enrollment"))
    if not enrollment.semester.is_current:
        messages.error(request, "Assessment is only available for the active semester.")
    elif not enrollment.enrollment_subjects.exists():
        messages.error(request, "Add at least one subject before assessment.")
    elif enrollment.status != Enrollment.Status.DRAFT:
        messages.info(request, "This enrollment has already been assessed.")
    else:
        enrollment.status = Enrollment.Status.ASSESSED
        enrollment.save(update_fields=["status"])
        messages.success(request, "Assessment submitted for administrator review.")
    return redirect("enrollment")


@login_required
@require_POST
@transaction.atomic
def pay_enrollment_fee(request):
    raise PermissionDenied("Only administrators can record payments.")


@login_required
def curriculum(request):
    student = _student(request)
    subjects = _curriculum_subjects(student).prefetch_related("prerequisites").order_by("year_level", "semester", "code")
    passed_ids = set(Grade.objects.filter(enrollment_subject__enrollment__in=student.portal_enrollments, status="Passed").values_list("enrollment_subject__section__subject_id", flat=True))
    failed_ids = set(Grade.objects.filter(enrollment_subject__enrollment__in=student.portal_enrollments, status="Failed").values_list("enrollment_subject__section__subject_id", flat=True))
    current_ids = set(EnrollmentSubject.objects.filter(enrollment__in=student.portal_enrollments, enrollment__status__in=["draft", "assessed", "paid", "official"]).values_list("section__subject_id", flat=True))
    status_by_id = {subject_id: "Passed" for subject_id in passed_ids}
    status_by_id.update({subject_id: "Failed" for subject_id in failed_ids if subject_id not in passed_ids})
    status_by_id.update({subject_id: "Currently Enrolled" for subject_id in current_ids if subject_id not in passed_ids | failed_ids})
    for subject in subjects:
        subject.student_status = status_by_id.get(subject.pk, "Not Yet Taken")
    return render(request, "portal/curriculum.html", {"student": student, "subjects": subjects, "passed_count": sum(subject.pk in passed_ids for subject in subjects)})


@login_required
def faculty_evaluation(request):
    student = _student(request)
    form = EvaluationForm(request.POST or None, student=student)
    if request.method == "POST" and form.is_valid():
        faculty = form.cleaned_data["faculty"]
        subject = form.cleaned_data["subject"]
        semester = _current_semester()
        try:
            evaluation = FacultyEvaluation(
                student=student, faculty=faculty, subject=subject, semester=semester,
                rating=form.cleaned_data["rating"], teaching_clarity=form.cleaned_data["teaching_clarity"],
                preparedness=form.cleaned_data["preparedness"], comments=form.cleaned_data["comments"],
            )
            with transaction.atomic():
                evaluation.save()
        except IntegrityError:
            messages.error(request, "You have already evaluated this faculty member for this subject.")
        else:
            messages.success(request, "Thank you. Your evaluation was submitted.")
            return redirect("faculty-evaluation")
    return render(request, "portal/evaluation.html", {"student": student, "form": form})


@login_required
def announcements(request):
    return render(request, "portal/announcements.html", {"announcements": Announcement.objects.filter(is_active=True)})


@login_required
def notifications(request):
    items = request.user.notifications.select_related("announcement")
    return render(request, "portal/notifications.html", {"notifications": items})


@login_required
@require_POST
def mark_notification_read(request, notification_id):
    notification = get_object_or_404(Notification, pk=notification_id, user=request.user)
    notification.is_read = True
    notification.save(update_fields=["is_read"])
    return redirect("notifications")


@login_required
def study_load(request):
    student = _student(request)
    semesters = Semester.objects.filter(enrollment__in=student.portal_enrollments)
    semester = _semester_filter(request, semesters)[0]
    enrollment = student.portal_enrollments.filter(semester=semester).first()
    lines = []
    if enrollment:
        lines = list(enrollment.enrollment_subjects.select_related("section__subject").all())
    return render(request, "portal/study_load.html", {"student": student, "enrollment": enrollment, "lines": lines})


@login_required
def statement(request):
    return _ledger_page(request, "portal/statement.html")


@login_required
def faculty_classes(request):
    _role(request.user, User.Role.FACULTY, User.Role.ADMIN)
    sections = Section.objects.all() if request.user.role == User.Role.ADMIN else Section.objects.filter(faculty=request.user)
    sections = sections.select_related("subject", "semester").prefetch_related("enrollment_subjects__enrollment__student__user", "enrollment_subjects__grade", "schedules")
    return render(request, "portal/faculty_classes.html", {"sections": sections})


@login_required
@require_POST
def update_grade(request, item_id):
    # Keep the old route permission-checked, with one editor in Django Admin.
    if not request.user.can_manage_grades:
        raise PermissionDenied
    item = get_object_or_404(EnrollmentSubject, pk=item_id)
    if hasattr(item, "grade"):
        if not request.user.has_perm("portal.change_grade"):
            raise PermissionDenied
        return redirect("admin:portal_grade_change", item.grade.pk)
    if not request.user.has_perm("portal.add_grade"):
        raise PermissionDenied
    return redirect(f"{reverse('admin:portal_grade_add')}?enrollment_subject={item.pk}")
