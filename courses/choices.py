from django.utils.translation import gettext_lazy as _

# Languages a course can be taught in.
LANGUAGES = [
    ("ur", "اردو (Urdu)"),
    ("sd", "سنڌي (Sindhi)"),
    ("ps", "پښتو (Pashto)"),
    ("pa", "پنجابی (Punjabi)"),
    ("skr", "سرائیکی (Saraiki)"),
    ("bal", "بلوچی (Balochi)"),
    ("brh", "براہوئی (Brahui)"),
    ("hno", "ہندکو (Hindko)"),
    ("scl", "شینا (Shina)"),
    ("bft", "بلتی (Balti)"),
    ("en", "English"),
]

SUBJECTS = [
    ("literacy", _("Reading & Writing")),
    ("math", _("Mathematics")),
    ("science", _("Science")),
    ("english", _("English")),
    ("urdu", _("Urdu")),
    ("religion_ethics", _("Religion & Ethics")),
    ("life_skills", _("Life Skills & Health")),
    ("digital", _("Digital Skills")),
    ("vocational", _("Vocational Skills")),
]

LEVELS = [
    ("early", _("Early learning (age 3-5)")),
    ("primary_lower", _("Primary, grades 1-3")),
    ("primary_upper", _("Primary, grades 4-5")),
    ("middle", _("Middle, grades 6-8")),
    ("catch_up", _("Catch-up for out-of-school children")),
    ("adult", _("Adult literacy")),
]
