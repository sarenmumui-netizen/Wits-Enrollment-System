from decimal import Decimal
from secrets import token_hex

from django.conf import settings
from django.core.exceptions import ValidationError
from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class User(AbstractUser):
    class Role(models.TextChoices):
        STUDENT = "student", "Student"
        FACULTY = "faculty", "Faculty"
        ADMIN = "admin", "Administrator"

    role = models.CharField(max_length=12, choices=Role.choices, default=Role.STUDENT)
    email = models.EmailField(unique=True)

    @property
    def can_manage_grades(self):
        return self.is_staff and (self.is_superuser or self.role == self.Role.ADMIN)

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS = ["email"]

    def __str__(self):
        return self.get_full_name() or self.username


class Program(models.Model):
    code = models.CharField(max_length=12, unique=True)
    name = models.CharField(max_length=140)
    maximum_units = models.PositiveSmallIntegerField(default=24)

    def __str__(self):
        return f"{self.code} — {self.name}"


class StudentProfile(models.Model):
    use_sample_records = models.BooleanField(default=False, editable=False)
    sample_display_name = models.CharField(
        "Full Name", max_length=301, blank=True,
        help_text="Use a fictional first name followed by the family name. "
                  "For compound first names, edit the two fields under Users.",
    )

    @property
    def sample_only(self):
        return (self.use_sample_records and self.user.role == User.Role.STUDENT
                and not self.user.is_staff and not self.user.is_superuser
                and not self.enrollments.filter(is_sample=False).exists()
                and not self.ledgers.filter(is_sample=False).exists())

    @property
    def display_name(self):
        if not self.use_sample_records:
            return self.user.get_full_name() or self.user.get_username()
        if self.sample_display_name.strip():
            return self.sample_display_name.strip()
        if self.sample_only:
            return self.user.get_full_name() or "Sample student"
        return "Sample student"

    @property
    def portal_enrollments(self):
        return self.enrollments.filter(is_sample=self.use_sample_records)

    @property
    def portal_ledgers(self):
        return self.ledgers.filter(is_sample=self.use_sample_records)

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="student_profile")
    student_number = models.CharField(max_length=24, unique=True)
    program = models.ForeignKey(Program, on_delete=models.PROTECT)
    year_level = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(4)])
    section = models.CharField(max_length=16, default="A")
    admission_status = models.CharField(max_length=40, default="Regular")
    contact_number = models.CharField(max_length=32, blank=True)
    address = models.TextField(blank=True)
    guardian_name = models.CharField(max_length=120, blank=True)
    guardian_contact = models.CharField(max_length=32, blank=True)

    curriculum_year = models.CharField(max_length=16, blank=True)
    picture = models.BinaryField(blank=True, null=True)
    middle_name = models.CharField(max_length=150, blank=True)
    suffix = models.CharField(max_length=24, blank=True)
    gender = models.CharField(max_length=48, blank=True)
    contact_email = models.EmailField("email address", blank=True)
    citizenship = models.CharField(max_length=80, blank=True)
    birthdate = models.DateField(null=True, blank=True)
    civil_status = models.CharField(max_length=48, blank=True)
    religion = models.CharField(max_length=100, blank=True)
    place_of_birth = models.CharField(max_length=180, blank=True)
    birth_rank = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    disability = models.CharField(max_length=160, blank=True)
    parking_space = models.CharField(max_length=100, blank=True)
    residence = models.CharField("residence while enrolled", max_length=120, blank=True)
    facebook = models.CharField("Facebook account", max_length=200, blank=True)
    region = models.CharField(max_length=100, blank=True)
    province = models.CharField(max_length=100, blank=True)
    municipality = models.CharField(max_length=100, blank=True)
    telephone = models.CharField(max_length=32, blank=True)
    same_address = models.BooleanField("same as permanent address", default=False)
    current_address = models.TextField(blank=True)
    current_region = models.CharField(max_length=100, blank=True)
    current_province = models.CharField(max_length=100, blank=True)
    current_municipality = models.CharField(max_length=100, blank=True)
    current_telephone = models.CharField(max_length=32, blank=True)
    foreign_address = models.CharField(max_length=300, blank=True)
    father_name = models.CharField(max_length=150, blank=True)
    father_contact = models.CharField(max_length=32, blank=True)
    father_occupation = models.CharField(max_length=120, blank=True)
    mother_name = models.CharField(max_length=150, blank=True)
    mother_contact = models.CharField(max_length=32, blank=True)
    mother_occupation = models.CharField(max_length=120, blank=True)
    guardian_occupation = models.CharField(max_length=120, blank=True)
    emergency_name = models.CharField(max_length=150, blank=True)
    emergency_contact = models.CharField(max_length=32, blank=True)
    emergency_occupation = models.CharField(max_length=120, blank=True)
    emergency_relationship = models.CharField(max_length=80, blank=True)
    other_information = models.TextField(max_length=1500, blank=True)

    address_fields = ("address", "region", "province", "municipality", "telephone")

    def clean(self):
        if self.birthdate and self.birthdate > timezone.localdate():
            raise ValidationError({"birthdate": "Birthdate cannot be in the future."})
        if self.same_address:
            for field in self.address_fields:
                setattr(self, "current_" + field, getattr(self, field))

    @property
    def age(self):
        if self.birthdate:
            today = timezone.localdate()
            born = self.birthdate
            return today.year - born.year - ((today.month, today.day) < (born.month, born.day))

    @property
    def year_level_label(self):
        labels = {1: "First Year", 2: "Second Year", 3: "Third Year", 4: "Fourth Year"}
        return labels.get(self.year_level, "Unspecified")

    def __str__(self):
        return f"{self.student_number} — {self.display_name}"


class FacultyProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="faculty_profile")
    faculty_number = models.CharField(max_length=24, unique=True)
    department = models.CharField(max_length=120, blank=True)

    def __str__(self):
        return f"{self.faculty_number} — {self.user}"


class AcademicYear(models.Model):
    label = models.CharField(max_length=12, unique=True)
    starts_on = models.DateField()
    ends_on = models.DateField()
    is_current = models.BooleanField(default=False)

    def clean(self):
        if self.starts_on and self.ends_on and self.ends_on <= self.starts_on:
            raise ValidationError({"ends_on": "The academic year must end after it starts."})
        if self.is_current and AcademicYear.objects.filter(is_current=True).exclude(pk=self.pk).exists():
            raise ValidationError("Clear the previous current academic year first.")

    def __str__(self):
        return self.label


class Semester(models.Model):
    class Term(models.TextChoices):
        FIRST = "1st", "First Semester"
        SECOND = "2nd", "Second Semester"
        SUMMER = "Summer", "Summer"

    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name="semesters")
    term = models.CharField(max_length=8, choices=Term.choices)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["academic_year", "term"], name="unique_year_term")]
        ordering = ["-academic_year__starts_on", "term"]

    def clean(self):
        if self.starts_on and self.ends_on and self.ends_on <= self.starts_on:
            raise ValidationError({"ends_on": "The semester must end after it starts."})
        if self.is_current and Semester.objects.filter(is_current=True).exclude(pk=self.pk).exists():
            raise ValidationError("Clear the previous current semester first.")

    def __str__(self):
        return f"{self.academic_year} · {self.get_term_display()}"


class Subject(models.Model):
    program = models.ForeignKey(
        Program, on_delete=models.PROTECT, null=True, blank=True,
        help_text="Leave blank for the original shared demo catalog.",
    )
    code = models.CharField(max_length=16, unique=True)
    equivalent_code = models.CharField(max_length=16, blank=True)
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    lecture_units = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal("3.0"))
    laboratory_units = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal("0.0"))
    year_level = models.PositiveSmallIntegerField(default=1)
    semester = models.CharField(max_length=8, choices=Semester.Term.choices, default=Semester.Term.FIRST)
    prerequisites = models.ManyToManyField("self", symmetrical=False, blank=True, through="Prerequisite")

    def clean(self):
        if self.lecture_units is not None and self.laboratory_units is not None:
            if min(self.lecture_units, self.laboratory_units) < 0 or self.total_units <= 0:
                raise ValidationError("Units must be nonnegative with a positive total.")

    @property
    def total_units(self):
        return self.lecture_units + self.laboratory_units

    def __str__(self):
        return f"{self.code} — {self.title}"


class Prerequisite(models.Model):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name="prerequisite_links")
    prerequisite = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name="required_for")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["subject", "prerequisite"], name="unique_subject_prerequisite")]


class Section(models.Model):
    code = models.CharField(max_length=24)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name="sections")
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    semester = models.ForeignKey(Semester, on_delete=models.PROTECT)
    cluster = models.CharField(max_length=16, default="A")
    capacity = models.PositiveSmallIntegerField(default=40)
    faculty = models.ForeignKey(User, on_delete=models.PROTECT, related_name="teaching_sections", null=True, blank=True)
    mode_of_delivery = models.CharField(max_length=40, default="Face-to-face")
    remarks = models.CharField(max_length=180, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["code", "subject", "semester"], name="unique_section_subject_term")]

    def __str__(self):
        return f"{self.subject.code} / {self.code} ({self.semester})"

    def clean(self):
        if self.semester_id and self.academic_year_id != self.semester.academic_year_id:
            raise ValidationError("Select the academic year of the semester.")
        if self.pk and self.enrollment_subjects.exists() and Section.objects.filter(
            pk=self.pk
        ).exclude(subject_id=self.subject_id, semester_id=self.semester_id).exists():
            raise ValidationError("An assigned section cannot change subject or semester.")


class ClassSchedule(models.Model):
    class Day(models.IntegerChoices):
        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="schedules")
    day = models.PositiveSmallIntegerField(choices=Day.choices)
    starts_at = models.TimeField()
    ends_at = models.TimeField()
    room = models.CharField(max_length=40)
    session_type = models.CharField(max_length=16, default="Lecture")

    class Meta:
        ordering = ["day", "starts_at"]

    def clean(self):
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "End time must be after start time."})

    @property
    def duration_hours(self):
        start = self.starts_at.hour * 60 + self.starts_at.minute
        end = self.ends_at.hour * 60 + self.ends_at.minute
        return Decimal(end - start) / Decimal("60")

    def __str__(self):
        return f"{self.section} · {self.get_day_display()} {self.starts_at}"


class Enrollment(models.Model):
    is_sample = models.BooleanField(default=False)
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        DRAFT = "draft", "In Progress"
        ASSESSED = "assessed", "Assessed"
        PAID = "paid", "Fee paid"
        OFFICIAL = "official", "Completed"

    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="enrollments")
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    semester = models.ForeignKey(Semester, on_delete=models.PROTECT)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    year_level = models.PositiveSmallIntegerField(null=True, blank=True)
    payment_completed = models.BooleanField(
        "Simulated enrollment fee payment completed", default=False,
        help_text="Local demo only. Changing this flag does not post a ledger transaction.",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def self_enrollment_done(self):
        return self.status in (self.Status.ASSESSED, self.Status.PAID, self.Status.OFFICIAL)

    @property
    def student_status(self):
        if self.status == self.Status.OFFICIAL:
            return "Enrolled"
        return "Pending" if self.status == self.Status.PENDING else "In Progress"

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "semester", "is_sample"], name="unique_student_enrollment_term")]

    def __str__(self):
        return f"{self.student} / {self.semester}" + (" [Sample]" if self.is_sample else "")

    def clean(self):
        if self.semester_id and self.academic_year_id != self.semester.academic_year_id:
            raise ValidationError("Select the academic year of the semester.")

    @property
    def total_units(self):
        return sum((item.section.subject.total_units for item in self.enrollment_subjects.select_related("section__subject")), Decimal("0"))


class EnrollmentSubject(models.Model):
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name="enrollment_subjects")
    section = models.ForeignKey(Section, on_delete=models.PROTECT, related_name="enrollment_subjects")
    # Mirror the section subject so the database can enforce uniqueness across sections.
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, editable=False)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["enrollment", "section"], name="unique_enrollment_section"),
            models.UniqueConstraint(fields=["enrollment", "subject"], name="unique_enrollment_subject"),
        ]

    def __str__(self):
        return f"{self.enrollment.student.student_number} / {self.section}"

    def clean(self):
        if not self.enrollment_id or not self.section_id:
            return
        if self.enrollment.semester_id != self.section.semester_id:
            raise ValidationError("Section and enrollment must belong to the same semester.")
        if EnrollmentSubject.objects.filter(
            enrollment_id=self.enrollment_id, section__subject_id=self.section.subject_id
        ).exclude(pk=self.pk).exists():
            raise ValidationError("This student already has that subject this semester.")

    def save(self, *args, **kwargs):
        self.subject_id = self.section.subject_id
        if self.enrollment.semester_id != self.section.semester_id:
            raise ValidationError("Section and enrollment semesters differ.")
        super().save(*args, **kwargs)


class Grade(models.Model):
    enrollment_subject = models.OneToOneField(EnrollmentSubject, on_delete=models.CASCADE, related_name="grade")
    remarks = models.CharField(max_length=180, blank=True)
    legacy_percentages = models.JSONField(null=True, editable=False, verbose_name="Archived percentage record")
    mark_validators = [MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("5.00"))]
    prelim = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True, validators=mark_validators)
    midterm = models.DecimalField("Midterm grade", max_digits=5, decimal_places=2, null=True, blank=True, validators=mark_validators)
    prefinal = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True, validators=mark_validators)
    final = models.DecimalField("Final exam grade", max_digits=5, decimal_places=2, null=True, blank=True, validators=mark_validators)
    final_grade = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True, validators=mark_validators)
    status = models.CharField(max_length=24, default="Pending", choices=[
        ("Pending", "Pending"), ("Passed", "Passed"), ("Failed", "Failed"),
    ])
    professor = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True, related_name="entered_grades")

    def __str__(self):
        return str(self.enrollment_subject)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(**{f"{field}__range": (0, 5)}) | models.Q(**{f"{field}__isnull": True}),
                name=f"grade_{field}_five_point_range",
            )
            for field in ("prelim", "midterm", "prefinal", "final", "final_grade")
        ]

    def save(self, *args, **kwargs):
        fields = kwargs.get("update_fields")
        if fields is None or "final_grade" in fields or "status" in fields:
            if fields is not None:
                kwargs["update_fields"] = set(fields) | {"final_grade", "status"}
            self.final_grade = self._meta.get_field("final_grade").to_python(self.final_grade)
            if self.final_grade is None:
                self.status = "Pending"
            else:
                self.status = "Passed" if self.final_grade >= settings.GRADE_PASS_MARK else "Failed"
        self.full_clean()
        super().save(*args, **kwargs)


class StudentLedger(models.Model):
    is_sample = models.BooleanField(default=False)
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="ledgers")
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT)
    semester = models.ForeignKey(Semester, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "semester", "is_sample"], name="unique_student_ledger_term")]

    @property
    def balance(self):
        totals = self.transactions.aggregate(debit=models.Sum("debit"), credit=models.Sum("credit"))
        return (totals["debit"] or Decimal("0")).quantize(Decimal("0.01")) - (
            totals["credit"] or Decimal("0")
        ).quantize(Decimal("0.01"))

    def __str__(self):
        return f"{self.student} / {self.semester}" + (" [Sample]" if self.is_sample else "")

    def clean(self):
        if self.semester_id and self.semester.academic_year_id != self.academic_year_id:
            raise ValidationError("Select the academic year of the semester.")


def prototype_reference():
    return "PT-" + token_hex(8).upper()


class Transaction(models.Model):
    CHARGES = ("Tuition Fee", "Miscellaneous Fee", "Other Charges", "Laboratory Fees")
    PAYMENTS = ("Enrollment Payment", "Prelim Payment", "Midterm Payment",
                "Semi-Final Payment", "Final Payment", "Online Payment")
    category = models.CharField(max_length=32, blank=True, choices=[(c, c) for c in CHARGES + PAYMENTS])
    ledger = models.ForeignKey(StudentLedger, on_delete=models.CASCADE, related_name="transactions")
    transaction_date = models.DateField()
    posted_date = models.DateField()
    details = models.CharField(max_length=180)
    reference_number = models.CharField(
        max_length=32, unique=True, blank=True, default=prototype_reference,
        help_text="Internal prototype reference. Leave blank to generate one.",
    )
    debit = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(Decimal("0"))])
    credit = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(Decimal("0"))])
    processed_by = models.CharField(max_length=100, default="Demo Registrar")

    def clean(self):
        if self.category and self.debit is not None and self.credit is not None:
            amount, unused = (self.debit, self.credit) if self.category in self.CHARGES else (self.credit, self.debit)
            if amount <= 0 or unused != 0:
                raise ValidationError("Enter a positive debit for a fee or a positive credit for a payment, never both.")

    def save(self, *args, **kwargs):
        if not self.reference_number:
            self.reference_number = prototype_reference()
        super().save(*args, **kwargs)

    class Meta:
        ordering = ["transaction_date", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(debit__gte=Decimal("0")) & models.Q(credit__gte=Decimal("0")),
                name="transaction_nonnegative_amounts",
            )
        ]


class Announcement(models.Model):
    title = models.CharField(max_length=180)
    body = models.TextField()
    category = models.CharField(max_length=32, default="Announcement")
    published_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-published_at"]


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="notifications")
    announcement = models.ForeignKey(Announcement, on_delete=models.CASCADE, related_name="notifications", null=True, blank=True)
    title = models.CharField(max_length=180)
    body = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]


class FacultyEvaluation(models.Model):
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="evaluations")
    faculty = models.ForeignKey(User, on_delete=models.PROTECT, related_name="evaluations_received")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    semester = models.ForeignKey(Semester, on_delete=models.PROTECT)
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    teaching_clarity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    preparedness = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comments = models.TextField(blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["student", "faculty", "subject", "semester"], name="unique_student_faculty_evaluation")
        ]
