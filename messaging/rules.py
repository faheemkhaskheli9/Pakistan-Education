from courses.models import Enrollment


def can_message(teacher, student):
    """Only verified teachers, and only with students enrolled in one of their courses."""
    return (
        teacher.is_verified_teacher
        and student.is_student
        and Enrollment.objects.filter(student=student, course__teacher=teacher).exists()
    )
