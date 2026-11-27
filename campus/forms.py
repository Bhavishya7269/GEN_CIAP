from django import forms
from django.contrib.auth.models import User
from django.utils import timezone

from .models import Event


class Signup(forms.Form):
    name = forms.CharField(max_length=150)
    email = forms.EmailField(max_length=150)
    confirm_email = forms.EmailField(max_length=150, label="Confirm Email")
    department = forms.CharField(max_length=100)
    year = forms.IntegerField(min_value=1, max_value=12)
    password = forms.CharField(
        min_length=10, max_length=128, strip=False, widget=forms.PasswordInput
    )
    confirm_password = forms.CharField(
        min_length=10,
        max_length=128,
        strip=False,
        widget=forms.PasswordInput,
        label="Confirm Password",
    )

    def clean_email(self):
        from django.db.models import Q

        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(Q(username__iexact=email) | Q(email__iexact=email)).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        data = super().clean()
        email = (data.get("email") or "").lower()
        confirm_email = (data.get("confirm_email") or "").lower()
        if email and confirm_email and email != confirm_email:
            self.add_error("confirm_email", "Email addresses do not match.")
        password = data.get("password")
        confirm = data.get("confirm_password")
        if password and confirm and password != confirm:
            self.add_error("confirm_password", "Passwords do not match.")
        return data


class Login(forms.Form):
    email = forms.CharField(max_length=150, label="Email or Username")
    password = forms.CharField(strip=False, widget=forms.PasswordInput)
    remember_me = forms.BooleanField(
        required=False, initial=True, label="Remember me for 30 days"
    )


class ForgotPasswordForm(forms.Form):
    email = forms.EmailField(max_length=150, label="Registered Email Address")


class ResetPasswordForm(forms.Form):
    password = forms.CharField(
        min_length=10,
        max_length=128,
        strip=False,
        widget=forms.PasswordInput,
        label="New Password",
    )
    confirm_password = forms.CharField(
        min_length=10,
        max_length=128,
        strip=False,
        widget=forms.PasswordInput,
        label="Confirm New Password",
    )

    def clean(self):
        data = super().clean()
        password = data.get("password")
        confirm = data.get("confirm_password")
        if password and confirm and password != confirm:
            self.add_error("confirm_password", "Passwords do not match.")
        return data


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
