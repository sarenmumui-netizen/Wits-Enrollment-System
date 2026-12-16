from django import forms
from django.contrib.auth import authenticate, get_user_model

from .models import FacultyEvaluation, StudentProfile

User = get_user_model()


class LoginForm(forms.Form):
    identifier = forms.CharField(
        label="Email address or student ID",
        max_length=254,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "Email Address/ID Number",
            "autocomplete": "username",
        }),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            "class": "form-control",
            "placeholder": "Password",
            "autocomplete": "current-password",
        }),
        strip=False,
    )

    def clean(self):
        data = super().clean()
        identifier = data.get("identifier")
        password = data.get("password")
        if identifier and password:
            user = User.objects.filter(email__iexact=identifier).first()
            if user is None:
                try:
                    profile = StudentProfile.objects.select_related("user").get(student_number__iexact=identifier)
                    user = profile.user
                except StudentProfile.DoesNotExist:
                    user = None
            username = user.get_username() if user else identifier
            self.user = authenticate(self.request, username=username, password=password)
            if self.user is None:
                raise forms.ValidationError("The email/student ID or password is incorrect.")
        return data

    def __init__(self, *args, **kwargs):
        self.request = kwargs.pop("request", None)
        super().__init__(*args, **kwargs)


class ProfileForm(forms.ModelForm):
    class Meta:
        model = StudentProfile
        fields = ["contact_number", "address", "guardian_name", "guardian_contact"]
        widgets = {"address": forms.Textarea(attrs={"rows": 2})}


class EvaluationForm(forms.ModelForm):
    class Meta:
        model = FacultyEvaluation
        fields = ["faculty", "subject", "rating", "teaching_clarity", "preparedness", "comments"]
        widgets = {
            "rating": forms.Select(choices=[(n, n) for n in range(1, 6)]),
            "teaching_clarity": forms.Select(choices=[(n, n) for n in range(1, 6)]),
            "preparedness": forms.Select(choices=[(n, n) for n in range(1, 6)]),
            "comments": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        student = kwargs.pop("student", None)
        super().__init__(*args, **kwargs)
        self.has_evaluation_options = False
        if student:
            from .models import EnrollmentSubject, Section, Subject

            assigned = EnrollmentSubject.objects.filter(
                enrollment__student=student,
                section__faculty__isnull=False,
                section__semester__is_current=True,
            )
            faculty_ids = assigned.values_list("section__faculty_id", flat=True).distinct()
            subject_ids = assigned.values_list("section__subject_id", flat=True).distinct()
            self.fields["faculty"].queryset = User.objects.filter(pk__in=faculty_ids, role=User.Role.FACULTY)
            self.fields["subject"].queryset = Subject.objects.filter(pk__in=subject_ids)
            self.has_evaluation_options = assigned.exists()
            self.student = student

    def clean(self):
        cleaned_data = super().clean()
        faculty = cleaned_data.get("faculty")
        subject = cleaned_data.get("subject")
        if faculty and subject and self.has_evaluation_options:
            from .models import Section

            assigned = Section.objects.filter(
                semester__is_current=True,
                faculty=faculty,
                subject=subject,
                enrollment_subjects__enrollment__student=self.student,
            ).exists()
            if not assigned:
                raise forms.ValidationError("Choose a faculty member and subject from your current classes.")
        return cleaned_data
