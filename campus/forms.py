from django import forms
from django.contrib.auth.models import User
from django.utils import timezone

from .models import Event


class Signup(forms.Form):
    name = forms.CharField(max_length=150)
    email = forms.EmailField(max_length=150)
    department = forms.CharField(max_length=100)
    year = forms.IntegerField(min_value=1, max_value=12)
    password = forms.CharField(
        min_length=10, max_length=128, strip=False, widget=forms.PasswordInput
    )

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(username=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class Login(forms.Form):
    email = forms.EmailField()
    password = forms.CharField(strip=False, widget=forms.PasswordInput)


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = [
            "title",
            "description",
            "starts_at",
            "deadline",
            "venue",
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
