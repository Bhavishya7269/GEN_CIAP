from django import forms
from django.contrib.auth.models import User
from django.utils import timezone

from .models import MAX_AGE, MIN_AGE, Event


class Signup(forms.Form):
    name = forms.CharField(
        max_length=150,
        label="Full Name",
        widget=forms.TextInput(
            attrs={"autocomplete": "name", "placeholder": "e.g. Alex Verma"}
        ),
    )
    department = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={"autocomplete": "off", "placeholder": "Optional · e.g. CSE"}
        ),
    )
    year = forms.IntegerField(
        min_value=1,
        max_value=12,
        required=False,
        widget=forms.NumberInput(attrs={"placeholder": "Optional · 1–4"}),
    )
    age = forms.IntegerField(
        min_value=MIN_AGE,
        max_value=MAX_AGE,
        label="Age (years)",
        help_text=f"Enter a whole number from {MIN_AGE} to {MAX_AGE}.",
        widget=forms.NumberInput(attrs={"step": 1}),
        error_messages=dict.fromkeys(
            ("required", "invalid", "min_value", "max_value"),
            f"Enter your age as a whole number from {MIN_AGE} to {MAX_AGE}.",
        ),
    )
    email = forms.EmailField(
        max_length=150,
        label="Email address",
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "placeholder": "you@college.edu"}
        ),
    )
    username = forms.RegexField(
        regex=r"^[a-zA-Z0-9_.-]+$",
        min_length=3,
        max_length=150,
        label="Username",
        help_text="3–150 characters: letters, numbers, or . _ - (different from your email).",
        widget=forms.TextInput(
            attrs={
                "autocomplete": "username",
                "autocapitalize": "none",
                "placeholder": "e.g. alex_v",
            }
        ),
        error_messages={
            "invalid": "Use only letters, numbers, dots, underscores, or hyphens.",
        },
    )
    password = forms.CharField(
        min_length=10,
        max_length=128,
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password", "placeholder": "Min 10 characters"}
        ),
    )
    confirm_password = forms.CharField(
        min_length=10,
        max_length=128,
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password", "placeholder": "Repeat password"}
        ),
        label="Confirm Password",
    )

    def clean_department(self):
        return (self.cleaned_data.get("department") or "").strip() or "General"

    def clean_year(self):
        return self.cleaned_data.get("year") or 1

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("This username is already taken.")
        return username

    def clean_email(self):
        from django.db.models import Q

        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(
            Q(username__iexact=email) | Q(email__iexact=email)
        ).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        data = super().clean()
        password = data.get("password")
        confirm = data.get("confirm_password")
        if password and confirm and password != confirm:
            self.add_error("confirm_password", "Passwords do not match.")
        return data


class Login(forms.Form):
    email = forms.CharField(
        max_length=150,
        label="Username",
        widget=forms.TextInput(
            attrs={
                "id": "login-username",
                "autocomplete": "username",
                "autocapitalize": "none",
                "placeholder": "Enter your username",
            }
        ),
    )
    password = forms.CharField(
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "current-password",
                "placeholder": "Enter your password",
            }
        ),
    )
    remember_me = forms.BooleanField(
        required=False, initial=True, label="Remember me for 30 days"
    )


class ForgotPasswordForm(forms.Form):
    email = forms.EmailField(
        max_length=150,
        label="Registered Email Address",
        widget=forms.EmailInput(attrs={"autocomplete": "username"}),
    )


class ResetPasswordForm(forms.Form):
    password = forms.CharField(
        min_length=10,
        max_length=128,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        label="New Password",
    )
    confirm_password = forms.CharField(
        min_length=10,
        max_length=128,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        label="Confirm New Password",
    )

    def clean(self):
        data = super().clean()
        password = data.get("password")
        confirm = data.get("confirm_password")
        if password and confirm and password != confirm:
            self.add_error("confirm_password", "Passwords do not match.")
        return data


class StudentProfileForm(forms.Form):
    name = forms.CharField(
        max_length=150, widget=forms.TextInput(attrs={"autocomplete": "name"})
    )
    department = forms.CharField(
        max_length=100, widget=forms.TextInput(attrs={"autocomplete": "off"})
    )
    year = forms.IntegerField(min_value=1, max_value=12)
    age = forms.IntegerField(min_value=MIN_AGE, max_value=MAX_AGE)


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = [
            "title",
            "description",
            "starts_at",
            "deadline",
            "venue",
            "location_url",
            "category",
            "capacity",
        ]
        labels = {
            "starts_at": "Event starts (UTC)",
            "deadline": "Registration deadline (UTC)",
        }
        widgets = {
            key: forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}
            )
            for key in ("starts_at", "deadline")
        }

    def clean_location_url(self):
        url = self.cleaned_data.get("location_url", "")
        if url and not url.lower().startswith(("https://", "http://")):
            raise forms.ValidationError("Use an HTTP or HTTPS link.")
        return url

    def clean(self):
        data = super().clean()
        if data.get("starts_at") and data["starts_at"] <= timezone.now():
            self.add_error("starts_at", "Choose a future start time.")
        if (
            data.get("deadline")
            and data.get("starts_at")
            and data["deadline"] > data["starts_at"]
        ):
            self.add_error("deadline", "Registration must close by the start time.")
        if data.get("capacity", 0) < 1:
            self.add_error("capacity", "Provide at least one seat.")
        if (
            self.instance.pk
            and data.get("capacity", 0) < self.instance.registrations.count()
        ):
            self.add_error(
                "capacity", "Capacity cannot be lower than the number registered."
            )
        return data


class Announcement(forms.Form):
    message = forms.CharField(max_length=1000, widget=forms.Textarea)
