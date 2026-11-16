from django.core.management.base import BaseCommand

from accounts.models import User
from courses.models import Course, Lesson
from earnings.models import SponsorFund
from teachers.models import TeacherProfile


class Command(BaseCommand):
    help = "Create a demo teacher, student, sponsor fund and an Urdu literacy course."

    def handle(self, *args, **options):
        teacher, created = User.objects.get_or_create(
            username="teacher_demo", defaults={"role": User.Role.TEACHER, "first_name": "Ayesha", "district": "Thatta"}
        )
        if created:
            teacher.set_password("demo12345")
            teacher.save()
        TeacherProfile.objects.get_or_create(
            user=teacher,
            defaults={
                "legal_name": "Ayesha (demo)", "status": TeacherProfile.Status.APPROVED,
                "years_experience": 5, "consent_social_media": True,
            },
        )
        student, created = User.objects.get_or_create(
            username="student_demo", defaults={"role": User.Role.STUDENT, "first_name": "Ali", "district": "Thatta"}
        )
        if created:
            student.set_password("demo12345")
            student.save()

        course, _ = Course.objects.get_or_create(
            teacher=teacher,
            title="اردو حروفِ تہجی",
            defaults={
                "description": "بچوں کے لیے اردو کے حروف پڑھنا اور لکھنا سیکھیں۔",
                "language": "ur",
                "subject": "literacy",
                "level": "catch_up",
                "is_published": True,
            },
        )
        lessons = [
            ("ا ب پ ت", "ا سے انار، ب سے بکری، پ سے پتنگ، ت سے تتلی۔"),
            ("ٹ ث ج چ", "ٹ سے ٹماٹر، ث سے ثمر، ج سے جہاز، چ سے چڑیا۔"),
            ("ح خ د ڈ", "ح سے حلوہ، خ سے خرگوش، د سے دروازہ، ڈ سے ڈول۔"),
        ]
        for order, (title, body) in enumerate(lessons, start=1):
            Lesson.objects.get_or_create(course=course, order=order, defaults={"title": title, "body": body})

        if not SponsorFund.objects.exists():
            SponsorFund.objects.create(sponsor_name="Demo Sponsor", amount_pkr=10000, note="Demo fund")

        self.stdout.write(self.style.SUCCESS("Demo data ready. Logins: teacher_demo / student_demo, password demo12345"))
