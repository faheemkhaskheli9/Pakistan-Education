from io import StringIO
from unittest import mock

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

    FORM = {"guardian_name": "Amina", "relation": "mother", "guardian_phone": "+92 300 1234567", "agree": "on"}

    def give(self, child, **changes):
        self.client.force_login(child)
        self.client.post(reverse("guardian_consent"), {**self.FORM, **changes})
        return GuardianConsent.objects.get(student=child)

    def confirm(self, consent, action="confirm_by_phone", note="Called mother, name checked"):
        from accounts.testing import login_staff

        consent.confirmation_note = note
        consent.save(update_fields=["confirmation_note"])
        staff = User.objects.get_or_create(username="staff", defaults={"is_staff": True, "is_superuser": True})[0]
        login_staff(self.client, staff)
        self.client.post(reverse("admin:accounts_guardianconsent_changelist"), {"action": action, "_selected_action": [consent.pk]})
        consent.refresh_from_db()
        return consent

    def test_consent_counts_only_after_staff_confirmation(self):
        child = User.objects.create_user("c", password="pw123456", birth_year=2016)
        self.client.force_login(child)
        self.client.post(reverse("guardian_consent"), {k: v for k, v in self.FORM.items() if k != "agree"})
        self.assertFalse(GuardianConsent.objects.exists())  # the agreement box is required
        consent = self.give(child, female_teachers_only="on")
        self.assertEqual((consent.status, consent.guardian_phone), ("pending", "03001234567"))
        self.assertFalse(User.objects.get(pk=child.pk).guardian_consent_active)
        self.assertEqual(self.confirm(consent, note="").status, "pending")  # a note is required
        consent = self.confirm(consent)
        self.assertEqual((consent.status, consent.confirmation_method), ("confirmed", "phone_call"))
        self.assertEqual(consent.confirmed_by.username, "staff")
        self.assertTrue(User.objects.get(pk=child.pk).guardian_consent_active)

    def test_child_cannot_remove_protection_or_change_guardian_without_new_confirmation(self):
        child = User.objects.create_user("c", password="pw123456", birth_year=2016)
        consent = self.confirm(self.give(child, female_teachers_only="on"))
        consent = self.give(child, female_teachers_only="")  # child unticks female-only
        self.assertEqual(consent.status, "pending")
        self.assertFalse(User.objects.get(pk=child.pk).guardian_consent_active)
        consent = self.confirm(consent)
        consent = self.give(child, female_teachers_only="on")  # adding a protection is immediate
        self.assertEqual(consent.status, "confirmed")
        consent = self.give(child, female_teachers_only="on", guardian_phone="03111111111")
        self.assertEqual(consent.status, "pending")

    def test_withdraw_and_give_again_needs_confirmation(self):
        child = User.objects.create_user("c", password="pw123456", birth_year=2016)
        self.confirm(self.give(child))
        self.client.force_login(child)
        self.client.post(reverse("revoke_guardian_consent"))
        self.assertFalse(User.objects.get(pk=child.pk).guardian_consent_active)
        self.assertEqual(self.give(child).status, "pending")

    def test_teacher_or_staff_number_refused(self):
        User.objects.create_user("t", password="pw123456", role="teacher", phone="0300-1234567")
        child = User.objects.create_user("c", password="pw123456", birth_year=2016)
        self.client.force_login(child)
        response = self.client.post(reverse("guardian_consent"), self.FORM)
        self.assertContains(response, "This number cannot be used")
        self.assertFalse(GuardianConsent.objects.exists())

    def test_rejected_consent_not_active(self):
        child = User.objects.create_user("c", password="pw123456", birth_year=2016)
        consent = self.confirm(self.give(child), action="reject")
        self.assertEqual(consent.status, "rejected")
        self.assertFalse(User.objects.get(pk=child.pk).guardian_consent_active)
        self.assertEqual(self.give(child).status, "pending")  # can be sent again

    @override_settings(GUARDIAN_PHONE_REVIEW_LIMIT=2)
    def test_shared_phone_highlighted(self):
        for name in ("a", "b", "c"):
            self.give(User.objects.create_user(name, password="pw123456", birth_year=2016))
        consent = GuardianConsent.objects.get(student__username="c")
        self.assertEqual(consent.children_on_same_phone(), 2)
        self.confirm(consent)
        page = self.client.get(reverse("admin:accounts_guardianconsent_changelist"))
        self.assertContains(page, "(check)")

    @override_settings(SMS_BACKEND="accounts.sms.console_backend")
    def test_sms_code_step_when_configured(self):
        sent = []
        child = User.objects.create_user("c", password="pw123456", birth_year=2016)
        with mock.patch("accounts.sms.console_backend", side_effect=lambda phone, text: sent.append((phone, text))):
            consent = self.give(child)
        phone, text = sent[0]
        code = text.rsplit(" ", 1)[1]
        self.assertEqual(phone, "03001234567")
        self.assertEqual(self.confirm(consent).status, "pending")  # staff cannot confirm before the code
        self.client.force_login(child)
        self.client.post(reverse("guardian_phone_code"), {"code": "000000"})
        consent.refresh_from_db()
        self.assertIsNone(consent.phone_verified_at)
        self.client.post(reverse("guardian_phone_code"), {"code": code})
        consent.refresh_from_db()
        self.assertIsNotNone(consent.phone_verified_at)
        self.assertEqual(self.confirm(consent).status, "confirmed")

    def test_sms_step_off_by_default(self):
        child = User.objects.create_user("c", password="pw123456", birth_year=2016)
        self.give(child)
        self.assertEqual(self.client.post(reverse("guardian_phone_code"), {"code": "1"}).status_code, 403)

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
