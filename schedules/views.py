from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.http import require_http_methods, require_safe

from accounts.decorators import resident_required, staff_required
from accounts.utils import save_form_atomically

from .forms import AnnouncementForm, ScheduleForm
from .models import Announcement, RouteSchedule
from .services import DAY_INDEX, current_announcements, upcoming_for_barangay

# Every view below is protected in the view itself: resident_required / staff_required
# check login AND role before the view body runs (not only by hiding buttons in templates).
# Read-only views accept GET/HEAD only. Changes happen on POST only, then redirect.


# ---------- Resident (read-only, own barangay only: BR-10) ----------

@resident_required
@require_safe
def resident_schedules(request):
    return render(request, "schedules/resident_schedules.html", {
        "items": upcoming_for_barangay(request.user.barangay),
    })


@resident_required
@require_safe
def resident_announcements(request):
    return render(request, "schedules/resident_announcements.html", {
        "announcements": current_announcements(request.user.barangay),
    })


# ---------- Staff: schedules (own barangay only: BR-08) ----------

def _own_schedules(request):
    return RouteSchedule.objects.filter(barangay=request.user.barangay)


@staff_required
@require_safe
def staff_schedules(request):
    schedules = sorted(
        _own_schedules(request),
        key=lambda s: (DAY_INDEX[s.collection_day], s.collection_time),
    )
    return render(request, "schedules/staff_schedule_list.html", {"schedules": schedules})


@staff_required
@require_http_methods(["GET", "POST"])
def schedule_create(request):
    form = ScheduleForm(request.POST or None, barangay=request.user.barangay)
    if request.method == "POST" and save_form_atomically(request, form, "Schedule added."):
        return redirect("schedules:staff_schedules")
    return render(request, "form_page.html", {
        "form": form, "title": "Add collection schedule", "submit_label": "Save schedule",
        "cancel_url": reverse_lazy("schedules:staff_schedules"),
    })


@staff_required
@require_http_methods(["GET", "POST"])
def schedule_edit(request, pk):
    schedule = get_object_or_404(_own_schedules(request), pk=pk)
    form = ScheduleForm(request.POST or None, instance=schedule, barangay=request.user.barangay)
    if request.method == "POST" and save_form_atomically(request, form, "Schedule updated."):
        return redirect("schedules:staff_schedules")
    return render(request, "form_page.html", {
        "form": form, "title": "Edit collection schedule", "submit_label": "Save changes",
        "cancel_url": reverse_lazy("schedules:staff_schedules"),
    })


@staff_required
@require_http_methods(["GET", "POST"])
def schedule_deactivate(request, pk):
    """Delete = deactivate (soft delete). GET shows a confirmation page; only POST changes data."""
    if request.method == "POST":
        with transaction.atomic():
            schedule = get_object_or_404(_own_schedules(request).select_for_update(), pk=pk)
            schedule.is_active = False
            schedule.save(update_fields=["is_active"])
        messages.success(request, "Schedule deactivated. Residents no longer see it.")
        return redirect("schedules:staff_schedules")
    schedule = get_object_or_404(_own_schedules(request), pk=pk)
    return render(request, "confirm.html", {
        "title": "Deactivate schedule",
        "message": f"Deactivate \"{schedule}\"? Residents will no longer see it. You can reactivate it by editing it.",
        "confirm_label": "Deactivate",
        "cancel_url": reverse_lazy("schedules:staff_schedules"),
    })


# ---------- Staff: announcements (own barangay only: BR-08) ----------

def _own_announcements(request):
    return Announcement.objects.filter(barangay=request.user.barangay)


@staff_required
@require_safe
def staff_announcements(request):
    return render(request, "schedules/staff_announcement_list.html", {
        "announcements": _own_announcements(request).select_related("posted_by"),
    })


@staff_required
@require_http_methods(["GET", "POST"])
def announcement_create(request):
    form = AnnouncementForm(request.POST or None, barangay=request.user.barangay, posted_by=request.user)
    if request.method == "POST" and save_form_atomically(request, form, "Announcement posted."):
        return redirect("schedules:staff_announcements")
    return render(request, "form_page.html", {
        "form": form, "title": "Post announcement", "submit_label": "Post announcement",
        "cancel_url": reverse_lazy("schedules:staff_announcements"),
    })


@staff_required
@require_http_methods(["GET", "POST"])
def announcement_edit(request, pk):
    announcement = get_object_or_404(_own_announcements(request), pk=pk)
    form = AnnouncementForm(
        request.POST or None, instance=announcement, barangay=request.user.barangay, posted_by=request.user
    )
    if request.method == "POST" and save_form_atomically(request, form, "Announcement updated."):
        return redirect("schedules:staff_announcements")
    return render(request, "form_page.html", {
        "form": form, "title": "Edit announcement", "submit_label": "Save changes",
        "cancel_url": reverse_lazy("schedules:staff_announcements"),
    })


@staff_required
@require_http_methods(["GET", "POST"])
def announcement_delete(request, pk):
    """GET shows a confirmation page; only POST deletes."""
    if request.method == "POST":
        with transaction.atomic():
            announcement = get_object_or_404(_own_announcements(request).select_for_update(), pk=pk)
            announcement.delete()
        messages.success(request, "Announcement deleted.")
        return redirect("schedules:staff_announcements")
    announcement = get_object_or_404(_own_announcements(request), pk=pk)
    return render(request, "confirm.html", {
        "title": "Delete announcement",
        "message": f"Permanently delete \"{announcement.title}\"?",
        "confirm_label": "Delete",
        "cancel_url": reverse_lazy("schedules:staff_announcements"),
    })