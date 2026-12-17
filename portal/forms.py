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


class ProfilePhotoForm(forms.ModelForm):
    photo = forms.FileField(label="Profile picture", required=False,
                            widget=forms.FileInput(attrs={"accept": "image/jpeg,image/png"}))
    remove_photo = forms.BooleanField(required=False, label="Remove picture")

    class Meta:
        model = StudentProfile
        fields = "__all__"

    def clean_photo(self):
        upload = self.cleaned_data.get("photo")
        if not upload:
            return None
        from io import BytesIO
        from PIL import Image, ImageOps

        if upload.size > 3 * 1024 * 1024:
            raise forms.ValidationError("Choose a photo up to 3 MB.")
        try:
            with Image.open(upload, formats=["JPEG", "PNG"]) as image:
                if image.width * image.height > 16000000:
                    raise forms.ValidationError("Choose a photo under 16 megapixels.")
                image.thumbnail((480, 480))
                portrait = ImageOps.exif_transpose(image).convert("RGB")
                portrait.info.clear()
                buffer = BytesIO()
                portrait.save(buffer, format="JPEG", quality=88)
                return buffer.getvalue()
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            raise forms.ValidationError("Choose a valid JPEG or PNG picture.")

    def save(self, commit=True):
        if self.cleaned_data.get("remove_photo"):
            self.instance.picture = None
        elif self.cleaned_data.get("photo"):
            self.instance.picture = self.cleaned_data["photo"]
        return super().save(commit=commit)


class ProfileForm(ProfilePhotoForm):
    no_suffix = forms.BooleanField(required=False)
    contact_number = forms.CharField(max_length=32, widget=forms.TextInput(attrs={"type": "tel"}))

    class Meta:
        model = StudentProfile
        fields = (
            "middle_name", "suffix", "gender", "contact_email", "contact_number", "citizenship",
            "birthdate", "civil_status", "religion", "place_of_birth", "birth_rank", "disability",
            "parking_space", "residence", "facebook", "same_address", "foreign_address",
            *StudentProfile.address_fields, *("current_" + f for f in StudentProfile.address_fields),
            "father_name", "father_contact", "father_occupation", "mother_name", "mother_contact",
            "mother_occupation", "guardian_name", "guardian_contact", "guardian_occupation",
            "emergency_name", "emergency_contact", "emergency_occupation", "emergency_relationship",
            "other_information",
        )
        widgets = {
            "birthdate": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "address": forms.TextInput(), "current_address": forms.TextInput(),
            "other_information": forms.Textarea(attrs={"rows": 5}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.use_sample_records:
            for name in ("middle_name", "suffix", "no_suffix"):
                self.fields.pop(name)
        self.initial["no_suffix"] = not self.instance.suffix
        self.initial["contact_email"] = self.instance.contact_email or self.instance.user.email
        for prefix in ("", "current_"):
            for name in StudentProfile.address_fields:
                self.fields[prefix + name].label = {
                    "address": "Street Address", "telephone": "Telephone/Mobile Number",
                }.get(name, name.title())

    def clean(self):
        data = super().clean()
        if data.get("no_suffix"):
            data["suffix"] = ""
        return data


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
                enrollment__in=student.portal_enrollments,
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
                enrollment_subjects__enrollment__in=self.student.portal_enrollments,
            ).exists()
            if not assigned:
                raise forms.ValidationError("Choose a faculty member and subject from your current classes.")
        return cleaned_data
