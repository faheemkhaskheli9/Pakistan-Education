"""Automatic screening of message text. A match never blocks a message: it puts it first in the review queue."""
import re
import unicodedata

# Urdu/Arabic-Indic and Persian digits to 0-9, so "۰۳۰۰" is seen as a phone number.
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
PHONE_RE = re.compile(r"(?:\+?92|0)3\d{9}")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
HANDLE_RE = re.compile(r"(?<![\w.])@[a-z0-9_.]{3,}")


def normalize(text):
    text = unicodedata.normalize("NFKC", text or "").translate(DIGITS).lower()
    return " ".join(text.split())


def screen(text, terms=None):
    """Sorted list of categories found in the text."""
    from .models import ScreeningTerm

    norm = normalize(text)
    if not norm:
        return []
    found = set()
    if PHONE_RE.search(re.sub(r"[\s\-.()]", "", norm)) or EMAIL_RE.search(norm) or HANDLE_RE.search(norm):
        found.add(ScreeningTerm.Category.CONTACT)
    if terms is None:
        terms = ScreeningTerm.objects.filter(active=True).values_list("term", "category")
    for term, category in terms:
        if category not in found and re.search(rf"(?<!\w){re.escape(term)}(?!\w)", norm):
            found.add(category)
    return sorted(found)


# Starting list (English, Roman Urdu and Urdu). Staff add more in the admin ("Screening terms").
DEFAULT_TERMS = {
    "contact": [
        "whatsapp", "whats app", "واٹس ایپ", "واٹس اپ", "snapchat", "instagram", "insta", "telegram", "imo",
        "facebook id", "fb id", "your number", "my number", "phone number", "apna number", "mera number",
        "number do", "number bhejo", "اپنا نمبر", "میرا نمبر", "نمبر دو", "نمبر بھیجو", "فون نمبر", "email",
    ],
    "meeting": [
        "meet me", "let's meet", "milo", "mujh se milo", "mil sakte", "milne aao", "akele", "alone", "address",
        "ghar ka pata", "kahan rehte", "ملو", "مجھ سے ملو", "ملنے آؤ", "ملاقات", "اکیلے", "گھر کا پتہ", "کہاں رہتے",
    ],
    "photos": [
        "photo", "photos", "pic", "pics", "picture", "selfie", "tasveer", "tasweer", "تصویر", "تصویریں", "فوٹو",
        "سیلفی", "camera on karo", "کیمرہ آن",
    ],
    "money": [
        "money", "paise", "paisay", "پیسے", "easypaisa", "jazzcash", "ایزی پیسہ", "جاز کیش", "gift", "tohfa",
        "تحفہ", "balance", "load karwa", "بیلنس",
    ],
    "secrecy": [
        "don't tell", "dont tell", "do not tell", "secret", "kisi ko mat batana", "kisi ko na batana",
        "ammi ko mat batana", "abbu ko mat batana", "delete kar do", "delete this", "کسی کو مت بتانا",
        "کسی کو نہ بتانا", "راز", "امی کو مت بتانا", "ابو کو مت بتانا", "ڈیلیٹ کر دو",
    ],
}
