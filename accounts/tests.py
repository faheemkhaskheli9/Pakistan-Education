from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from . import totp
from .models import GuardianConsent, StaffTwoFactor, User


class TotpTests(TestCase):
    def test_rfc6238_vector(self):
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890"
        self.assertEqual(totp.code_at(secret, totp.current_step(59)), "287082")
        self.assertEqual(totp.code_at(secret, totp.current_step(1111111109)), "081804")

    def test_code_cannot_be_reused(self):
        secret = totp.new_secret()
        code = totp.code_at(secret, totp.current_step())
        step = totp.matching_step(secret, code)
        self.assertIsNotNone(step)
        self.assertIsNone(totp.matching_step(secret, code, last_step=step))
        self.assertIsNone(totp.matching_step(secret, "000000x"))


@override_settings(STAFF_2FA_REQUIRED=True, LANGUAGE_CODE="en")
class StaffTwoFactorTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user("admin", password="pw123456", is_staff=True, is_superuser=True)
        self.client.force_login(self.staff)

    def enrol(self):
        out = StringIO()
        call_command("two_factor_setup", "admin", stdout=out)
        device = StaffTwoFactor.objects.get(user=self.staff)
        self.assertIn(device.secret, out.getvalue())
        return device

    def code(self, device):
        return totp.code_at(device.secret, totp.current_step())

    def test_secret_never_shown_in_browser(self):
        response = self.client.get("/admin/")
        self.assertRedirects(response, f"{reverse('two_factor')}?next=/admin/", fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("two_factor")), "Ask an administrator")
        self.assertFalse(StaffTwoFactor.objects.exists())
        device = self.enrol()
        self.assertNotContains(self.client.get(reverse("two_factor")), device.secret)

    def test_code_needed_after_every_login(self):
        device = self.enrol()
        self.client.post(reverse("two_factor"), {"code": "000000", "next": "/admin/"})
        self.assertEqual(self.client.get("/admin/").status_code, 302)
        response = self.client.post(reverse("two_factor"), {"code": self.code(device), "next": "/admin/"})
        self.assertRedirects(response, "/admin/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        self.client.logout()
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_lockout_survives_new_logins(self):
        device = self.enrol()
        for _ in range(5):
            response = self.client.post(reverse("two_factor"), {"code": "000000"})
        self.assertRedirects(response, reverse("login"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.client.force_login(self.staff)  # logging in again does not reset the lock
        self.client.post(reverse("two_factor"), {"code": self.code(device)})
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_unsafe_next_ignored(self):
        device = self.enrol()
        response = self.client.post(reverse("two_factor"), {"code": self.code(device), "next": "https://evil.example/"})
        self.assertRedirects(response, "/admin/", fetch_redirect_response=False)

    def test_non_staff_with_permissions_needs_code(self):
        from django.contrib.auth.models import Permission

        reviewer = User.objects.create_user("rev", password="pw123456")
        reviewer.user_permissions.add(Permission.objects.get(codename="view_teacherprofile"))
        self.client.force_login(reviewer)
        self.assertEqual(self.client.get("/private/teachers/1/x.png").status_code, 302)
        boss = User.objects.create_user("boss", password="pw123456", is_superuser=True)
        self.client.force_login(boss)
        self.assertEqual(self.client.get("/private/teachers/1/x.png").status_code, 302)

    def test_students_and_teachers_not_affected(self):
        self.client.force_login(User.objects.create_user("s", password="pw123456"))
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("two_factor")).status_code, 403)


@override_settings(LANGUAGE_CODE="en", GUARDIAN_CONSENT_UNDER_AGE=18)
class GuardianConsentTests(TestCase):
    def test_signup_requires_terms(self):
        data = {"username": "new", "first_name": "N", "role": "student", "preferred_language": "ur",
                "password1": "pw123456x", "password2": "pw123456x", "birth_year": 2015}
        self.client.post(reverse("signup"), data)
        self.assertFalse(User.objects.exists())
        self.client.post(reverse("signup"), {**data, "accept_terms": "on", "birth_year": 0})
        self.assertFalse(User.objects.exists())  # year 0 would have counted as an adult
        self.client.post(reverse("signup"), {**data, "accept_terms": "on"})
        user = User.objects.get()
        self.assertIsNotNone(user.accepted_terms_at)
        self.assertTrue(user.needs_guardian_consent)

    def test_adults_and_teachers_need_no_consent(self):
        from django.utils import timezone

        self.assertFalse(User(role="student", birth_year=1990).needs_guardian_consent)
        year = timezone.localdate().year
        self.assertTrue(User(role="student", birth_year=year - 18).needs_guardian_consent)  # may still be 17
        self.assertFalse(User(role="student", birth_year=year - 19).needs_guardian_consent)
        self.assertTrue(User(role="student").needs_guardian_consent)
        self.assertFalse(User(role="teacher").needs_guardian_consent)

    def test_guardian_gives_and_withdraws_consent(self):
        child = User.objects.create_user("c", password="pw123456", birth_year=2016)
        self.client.force_login(child)
        url = reverse("guardian_consent")
        self.client.post(url, {"guardian_name": "Amina", "relation": "mother", "guardian_phone": "03001234567"})
        self.assertFalse(GuardianConsent.objects.exists())  # the agreement box is required
        self.client.post(url, {"guardian_name": "Amina", "relation": "mother", "guardian_phone": "03001234567",
                               "female_teachers_only": "on", "agree": "on"})
        consent = GuardianConsent.objects.get()
        self.assertTrue(consent.female_teachers_only and child.guardian_consent_active)
        self.client.post(reverse("revoke_guardian_consent"))
        child.refresh_from_db()
        self.assertFalse(child.guardian_consent_active)

    def test_teachers_cannot_open_consent_page(self):
        self.client.force_login(User.objects.create_user("t", password="pw123456", role="teacher"))
        self.assertEqual(self.client.get(reverse("guardian_consent")).status_code, 403)


@override_settings(LANGUAGE_CODE="en")
class LegalAndStagingTests(TestCase):
    def test_legal_pages_render_in_both_languages(self):
        for slug in ("terms", "privacy", "safeguarding", "teacher-agreement", "child-consent"):
            for lang, text in (("en", "Version"), ("ur", 'dir="rtl"')):
                response = self.client.get(reverse("legal", args=[slug]), HTTP_ACCEPT_LANGUAGE=lang)
                self.assertContains(response, text)
        self.assertEqual(self.client.get("/legal/unknown/").status_code, 404)

    @override_settings(ENVIRONMENT="staging")
    def test_staging_banner_and_noindex(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, "STAGING")
        self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")

    @override_settings(ENVIRONMENT="production")
    def test_production_indexed(self):
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, "STAGING")
        self.assertFalse(response.has_header("X-Robots-Tag"))
