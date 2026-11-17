from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import GuardianConsent, User
from courses.models import Course, Lesson
from earnings.models import SponsorFund
from learning.models import Choice, Question
from teachers.models import PoliceCertificate, TeacherProfile


class Command(BaseCommand):
    help = "Create a demo teacher, student, sponsor fund and an Urdu literacy course."

    def handle(self, *args, **options):
        teacher, created = User.objects.get_or_create(
            username="teacher_demo", defaults={"role": User.Role.TEACHER, "first_name": "Ayesha", "district": "Thatta"}
        )
        if created:
            teacher.set_password("demo12345")
            teacher.save()
        profile, _ = TeacherProfile.objects.get_or_create(
            user=teacher,
            defaults={
                "legal_name": "Ayesha (demo)", "status": TeacherProfile.Status.APPROVED, "gender": "female",
                "years_experience": 5, "consent_social_media": True, "agreement_accepted_at": timezone.now(),
            },
        )
        if not profile.gender or not profile.agreement_accepted_at:
            profile.gender = profile.gender or "female"
            profile.agreement_accepted_at = profile.agreement_accepted_at or timezone.now()
            profile.save(update_fields=["gender", "agreement_accepted_at"])
        if profile.valid_police_certificate() is None:
            certificate = PoliceCertificate(
                profile=profile, issued_on=timezone.localdate(), status=PoliceCertificate.Status.ACCEPTED
            )
            certificate.document.save("police-demo.pdf", ContentFile(b"%PDF-1.4 demo"), save=False)
            certificate.save()
        student, created = User.objects.get_or_create(
            username="student_demo", defaults={"role": User.Role.STUDENT, "first_name": "Ali", "district": "Thatta"}
        )
        if created:
            student.set_password("demo12345")
            student.save()
        GuardianConsent.objects.get_or_create(
            student=student, defaults={
                "guardian_name": "Fatima (demo)", "relation": "mother", "guardian_phone": "03000000000",
                "status": GuardianConsent.Status.CONFIRMED, "confirmed_at": timezone.now(),
                "confirmation_method": GuardianConsent.Method.PHONE_CALL, "confirmation_note": "Demo data",
            },
        )

        course, _ = Course.objects.get_or_create(
            teacher=teacher,
            title="اردو حروفِ تہجی",
            defaults={
                "description": "بچوں کے لیے اردو کے حروف پڑھنا اور لکھنا سیکھیں۔",
                "language": "ur",
                "subject": "literacy",
                "level": "catch_up",
                "is_published": True,
                "review_status": Course.Review.APPROVED,
            },
        )
        lessons = [
            ("ا ب پ ت", "ا سے انار، ب سے بکری، پ سے پتنگ، ت سے تتلی۔"),
            ("ٹ ث ج چ", "ٹ سے ٹماٹر، ث سے ثمر، ج سے جہاز، چ سے چڑیا۔"),
            ("ح خ د ڈ", "ح سے حلوہ، خ سے خرگوش، د سے دروازہ، ڈ سے ڈول۔"),
        ]
        for order, (title, body) in enumerate(lessons, start=1):
            Lesson.objects.get_or_create(course=course, order=order, defaults={"title": title, "body": body})
        first = course.lessons.first()
        if not Question.objects.filter(lesson=first).exists():
            question = Question.objects.create(course=course, lesson=first, text="انار کس حرف سے شروع ہوتا ہے؟")
            for text, correct in (("ا", True), ("ب", False), ("ت", False)):
                Choice.objects.create(question=question, text=text, is_correct=correct)

        if not SponsorFund.objects.exists():
            SponsorFund.objects.create(sponsor_name="Demo Sponsor", amount_pkr=10000, note="Demo fund")

        self.stdout.write(self.style.SUCCESS("Demo data ready. Logins: teacher_demo / student_demo, password demo12345"))
