# Taleem For All (تعلیم سب کے لیے)

An online learning platform for out-of-school and under-served children in Pakistan, rural and urban.
Courses are taught in local languages by local teachers. Learning is free or very low cost for children;
teachers earn through sponsor-funded rewards and optional low-priced courses.

## Key ideas

- **Local languages**: Urdu, Sindhi, Pashto, Punjabi, Saraiki, Balochi, Brahui, Hindko, Shina, Balti, English. Interface in Urdu (right-to-left) and English.
- **Built for low connectivity**: server-rendered pages, tiny CSS, no heavy JavaScript, works offline for already opened lessons (service worker), installable on Android as an app.
- **For children who cannot read yet**: every lesson can carry a short voice recording.
- **Teachers earn without charging children** — see [docs/REVENUE_MODEL.md](docs/REVENUE_MODEL.md).

## Features (MVP)

| Who | Can do |
|---|---|
| Student | Sign up, browse/filter courses by language, subject and level, join, study lessons (text, audio, video), track progress |
| Teacher | Sign up, create courses and lessons, upload audio, see students and completions, view earnings, request payout to JazzCash / Easypaisa / bank |
| Admin | Record sponsor funds, confirm paid enrollments, approve payouts (Django admin) |

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo          # demo teacher, student, Urdu course, sponsor fund
python manage.py createsuperuser    # for /admin
python manage.py runserver
```

Demo logins: `teacher_demo` / `student_demo`, password `demo12345`.

Run tests: `python manage.py test`

## Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `SECRET_KEY` | dev key | Set in production |
| `DEBUG` | `1` | `0` in production |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma separated |
| `COMPLETION_REWARD_PKR` | `150` | Paid to teacher per student who completes a free course |
| `MIN_LESSONS_FOR_REWARD` | `3` | Course must have at least this many lessons to earn rewards |
| `TEACHER_SALE_SHARE` | `0.8` | Teacher share of a paid course price |
| `MIN_PAYOUT_PKR` | `500` | Minimum withdrawal |
| `PAYMENT_ACCOUNT_INFO` | placeholder | Wallet/account shown to students paying for a course |

## Project layout

```
accounts/   users with roles (student, teacher, sponsor), phone, district, language
courses/    courses, lessons, enrollments, progress, teacher tools
earnings/   sponsor funds, teacher earnings, payout requests
locale/ur/  Urdu interface translation
templates/  pages (RTL aware) and offline service worker
docs/       revenue model and roadmap
```

## Next steps

See [docs/ROADMAP.md](docs/ROADMAP.md).
