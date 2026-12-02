"""PD3 hardening tests for the core feature (schedules and announcements)."""
from datetime import time, timedelta
from unittest import mock

from django.db import IntegrityError, transaction
from django.core.exceptions import ValidationError
from django.db.models import ProtectedError
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from .models import Announcement, RouteSchedule
from .tests import BaseCase


def make_schedule(barangay, route="Main Road", day="MON", at=time(6, 0), category="RESIDUAL"):
    return RouteSchedule.objects.create(
        barangay=barangay, waste_category=category, route_name=route, collection_day=day, collection_time=at
    )


def make_announcement(barangay, user, title="Notice", message="Message text", **extra):
    return Announcement.objects.create(barangay=barangay, posted_by=user, title=title, message=message, **extra)


class LoginRequiredTests(BaseCase):
    def test_every_core_url_redirects_anonymous_users_to_login(self):
        s = make_schedule(self.b1)
        a = make_announcement(self.b1, self.staff1)
        urls = [
            reverse("schedules:resident_schedules"),
            reverse("schedules:resident_announcements"),
            reverse("schedules:staff_schedules"),
            reverse("schedules:schedule_create"),
            reverse("schedules:schedule_edit", args=[s.pk]),
            reverse("schedules:schedule_deactivate", args=[s.pk]),
            reverse("schedules:staff_announcements"),
            reverse("schedules:announcement_create"),
            reverse("schedules:announcement_edit", args=[a.pk]),
            reverse("schedules:announcement_delete", args=[a.pk]),
        ]
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response["Location"].startswith(reverse("accounts:login")))

    def test_anonymous_post_saves_nothing(self):
        self.client.post(reverse("schedules:schedule_create"), self.schedule_data)
        self.client.post(reverse("schedules:announcement_create"), {"title": "Hello", "message": "World"})
        self.assertEqual(RouteSchedule.objects.count(), 0)
        self.assertEqual(Announcement.objects.count(), 0)


class ValidationTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.login("staff1@example.com")
        self.url = reverse("schedules:schedule_create")

    def post_schedule(self, **changes):
        return self.client.post(self.url, dict(self.schedule_data, **changes))

    def test_valid_schedule_shows_success_message(self):
        response = self.client.post(self.url, self.schedule_data, follow=True)
        self.assertContains(response, "Schedule added.")

    def test_blank_and_whitespace_route_name_rejected(self):
        for value in ["", "     "]:
            with self.subTest(value=value):
                response = self.post_schedule(route_name=value)
                self.assertIn("route_name", response.context["form"].errors)
        self.assertEqual(RouteSchedule.objects.count(), 0)

    def test_short_route_name_rejected(self):
        self.assertIn("route_name", self.post_schedule(route_name="ab").context["form"].errors)

    def test_invalid_time_rejected(self):
        self.assertIn("collection_time", self.post_schedule(collection_time="25:99").context["form"].errors)

    def test_invalid_day_and_category_rejected(self):
        self.assertIn("collection_day", self.post_schedule(collection_day="XYZ").context["form"].errors)
        self.assertIn("waste_category", self.post_schedule(waste_category="PLASTIC").context["form"].errors)
        self.assertEqual(RouteSchedule.objects.count(), 0)

    def test_duplicate_route_rejected_ignoring_case_and_spaces(self):
        self.post_schedule()
        response = self.post_schedule(route_name="  main   ROAD ")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(RouteSchedule.objects.count(), 1)

    def test_error_message_shown_on_invalid_post(self):
        response = self.post_schedule(route_name="")
        self.assertContains(response, "Please correct the errors below.")

    def test_blank_title_and_long_message_rejected(self):
        url = reverse("schedules:announcement_create")
        self.assertIn("title", self.client.post(url, {"title": "   ", "message": "ok"}).context["form"].errors)
        too_long = self.client.post(url, {"title": "Valid title", "message": "x" * 2001})
        self.assertIn("message", too_long.context["form"].errors)
        self.assertEqual(Announcement.objects.count(), 0)

    def test_editing_expiry_before_posting_time_rejected(self):
        a = make_announcement(self.b1, self.staff1)
        response = self.client.post(
            reverse("schedules:announcement_edit", args=[a.pk]),
            {"title": "Notice", "message": "Message text", "expires_at": "2000-01-01T08:00"},
        )
        self.assertIn("expires_at", response.context["form"].errors)
        a.refresh_from_db()
        self.assertIsNone(a.expires_at)


class SecurityTests(BaseCase):
    def test_get_never_changes_data(self):
        s = make_schedule(self.b1)
        a = make_announcement(self.b1, self.staff1)
        self.login("staff1@example.com")
        self.assertEqual(self.client.get(reverse("schedules:schedule_deactivate", args=[s.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("schedules:announcement_delete", args=[a.pk])).status_code, 200)
        s.refresh_from_db()
        self.assertTrue(s.is_active)
        self.assertTrue(Announcement.objects.filter(pk=a.pk).exists())

    def test_other_http_methods_are_blocked(self):
        s = make_schedule(self.b1)
        self.login("staff1@example.com")
        self.assertEqual(self.client.put(reverse("schedules:schedule_edit", args=[s.pk])).status_code, 405)
        self.assertEqual(self.client.delete(reverse("schedules:schedule_deactivate", args=[s.pk])).status_code, 405)
        self.assertEqual(self.client.post(reverse("schedules:resident_schedules")).status_code, 403)

    def test_csrf_token_is_enforced_on_posts(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.staff1)
        response = strict.post(reverse("schedules:schedule_create"), self.schedule_data)
        self.assertContains(response, "Form expired", status_code=403)
        self.assertEqual(RouteSchedule.objects.count(), 0)

    def test_user_text_is_escaped_not_run_as_html(self):
        payload = "<script>alert(1)</script>"
        make_announcement(self.b1, self.staff1, title=payload, message=payload)
        self.login("res1@example.com")
        response = self.client.get(reverse("schedules:resident_announcements"))
        self.assertNotContains(response, payload)
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")

    def test_resident_cannot_change_staff_records(self):
        s = make_schedule(self.b1)
        a = make_announcement(self.b1, self.staff1)
        self.login("res1@example.com")
        edit = dict(self.schedule_data, route_name="Hacked Route")
        self.assertEqual(self.client.post(reverse("schedules:schedule_edit", args=[s.pk]), edit).status_code, 403)
        self.assertEqual(self.client.post(reverse("schedules:schedule_deactivate", args=[s.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("schedules:announcement_delete", args=[a.pk])).status_code, 403)
        s.refresh_from_db()
        self.assertEqual(s.route_name, "Main Road")
        self.assertTrue(s.is_active)
        self.assertTrue(Announcement.objects.filter(pk=a.pk).exists())

    def test_staff_cannot_touch_other_barangay_announcement(self):
        a = make_announcement(self.b2, self.staff2, title="Labangon notice")
        self.login("staff1@example.com")
        data = {"title": "Changed title", "message": "Changed", "expires_at": ""}
        self.assertEqual(self.client.get(reverse("schedules:announcement_edit", args=[a.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("schedules:announcement_edit", args=[a.pk]), data).status_code, 404)
        self.assertEqual(self.client.post(reverse("schedules:announcement_delete", args=[a.pk])).status_code, 404)
        a.refresh_from_db()
        self.assertEqual(a.title, "Labangon notice")

    def test_staff_cannot_forge_barangay_or_author_with_extra_fields(self):
        self.login("staff1@example.com")
        self.client.post(reverse("schedules:schedule_create"), dict(self.schedule_data, barangay=self.b2.pk))
        self.client.post(reverse("schedules:announcement_create"), {
            "title": "Forged", "message": "Body", "barangay": self.b2.pk, "posted_by": self.staff2.pk,
        })
        self.assertEqual(RouteSchedule.objects.get().barangay, self.b1)
        announcement = Announcement.objects.get()
        self.assertEqual(announcement.barangay, self.b1)
        self.assertEqual(announcement.posted_by, self.staff1)


class ErrorHandlingTests(BaseCase):
    def test_unknown_ids_return_404_not_a_crash(self):
        self.login("staff1@example.com")
        for name in ["schedule_edit", "schedule_deactivate", "announcement_edit", "announcement_delete"]:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(f"schedules:{name}", args=[999999])).status_code, 404)
                self.assertEqual(self.client.post(reverse(f"schedules:{name}", args=[999999])).status_code, 404)

    def test_huge_or_malformed_ids_return_404(self):
        self.login("staff1@example.com")
        for path in [
            "/portal/schedules/99999999999999999999999999/edit/",
            "/portal/schedules/abc/edit/",
            "/portal/announcements/-1/delete/",
        ]:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_custom_404_page_has_no_debug_traceback(self):
        response = self.client.get("/no/such/page/")
        self.assertContains(response, "Page not found", status_code=404)
        self.assertNotContains(response, "Traceback", status_code=404)

    def test_custom_500_page_hides_the_error_details(self):
        self.login("res1@example.com")
        quiet_client = Client(raise_request_exception=False)
        quiet_client.force_login(self.res1)
        with mock.patch("schedules.views.upcoming_for_barangay", side_effect=RuntimeError("secret boom")):
            with self.assertLogs("django.request", level="ERROR"):
                response = quiet_client.get(reverse("schedules:resident_schedules"))
        self.assertContains(response, "Something went wrong", status_code=500)
        self.assertNotContains(response, "secret boom", status_code=500)

    def test_save_conflict_becomes_a_form_error_not_a_crash(self):
        self.login("staff1@example.com")
        with mock.patch.object(RouteSchedule, "save", side_effect=IntegrityError("duplicate")):
            response = self.client.post(reverse("schedules:schedule_create"), self.schedule_data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "conflicts with an existing one")
        self.assertEqual(RouteSchedule.objects.count(), 0)


class DataIntegrityTests(BaseCase):
    def test_database_rejects_duplicate_schedule(self):
        make_schedule(self.b1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_schedule(self.b1)

    def test_database_rejects_expiry_before_posting(self):
        now = timezone.now()
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_announcement(self.b1, self.staff1, posted_at=now, expires_at=now - timedelta(hours=1))

    def test_model_validation_rejects_expiry_before_posting(self):
        now = timezone.now()
        a = Announcement(
            barangay=self.b1, posted_by=self.staff1, title="T", message="M",
            posted_at=now, expires_at=now - timedelta(hours=1),
        )
        with self.assertRaises(ValidationError):
            a.full_clean()

    def test_protected_foreign_keys_block_deletes(self):
        make_announcement(self.b1, self.staff1)
        with self.assertRaises(ProtectedError):
            self.staff1.delete()
        with self.assertRaises(ProtectedError):
            self.b1.delete()

    def test_deactivating_keeps_the_record(self):
        s = make_schedule(self.b1)
        self.login("staff1@example.com")
        self.client.post(reverse("schedules:schedule_deactivate", args=[s.pk]))
        self.assertTrue(RouteSchedule.objects.filter(pk=s.pk, is_active=False).exists())