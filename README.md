# Taleem For All (تعلیم سب کے لیے)

An online learning platform for out-of-school and under-served children in Pakistan, rural and urban.
Courses are taught in local languages by local teachers. Learning is free or very low cost for children;
teachers earn through sponsor-funded rewards and optional low-priced courses.

## Key ideas

- **Local languages**: Urdu, Sindhi, Pashto, Punjabi, Saraiki, Balochi, Brahui, Hindko, Shina, Balti, English. Interface in Urdu (right-to-left) and English.
- **Built for low connectivity**: server-rendered pages, tiny CSS, no heavy JavaScript, works offline for already opened lessons (service worker), installable on Android as an app.
- **For children who cannot read yet**: every lesson can carry a short voice recording.
- **Video lessons**: teachers record lectures in the browser (phone camera or screen) or upload recorded videos; YouTube links are embedded.
- **Teachers earn without charging children** — see [docs/REVENUE_MODEL.md](docs/REVENUE_MODEL.md).

## Features (MVP)

| Who | Can do |
|---|---|
| Student | Sign up, browse/filter courses by language, subject and level, join, study lessons (text, audio, video), track progress |
| Teacher | Sign up, create courses and lessons, upload audio, record or upload video lectures, add YouTube links, see students and completions, view earnings, request payout to JazzCash / Easypaisa / bank |
| Admin | Review and approve teacher videos (approval pays the teacher), record sponsor funds, confirm paid enrollments, approve payouts (Django admin) |

### Video lessons

- **YouTube**: paste any YouTube link (watch, youtu.be, shorts); it is embedded with privacy-enhanced mode.
- **Record in browser**: on the lesson form, "Record with camera" (phones too) or "Record screen" (desktop, with microphone). Recorded at low bitrate so uploads and playback work on mobile data.
- **Upload**: mp4, webm, 3gp, mov, mkv up to `MAX_VIDEO_UPLOAD_MB`.
- **Review and payment**: uploaded/recorded videos stay hidden from students until an admin approves them
  (Admin → Lessons → filter "Waiting for review" → "Approve video and pay teacher"). Approval pays
  `VIDEO_LESSON_REWARD_PKR` from sponsor funds, once per lesson. Replacing a video sends it for review again but is not paid twice.
  To reject, set the status to "Rejected" and write a review note; the teacher sees it and can re-upload.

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
| `VIDEO_LESSON_REWARD_PKR` | `300` | Paid to teacher once per approved recorded video lesson |
| `MAX_VIDEO_UPLOAD_MB` | `300` | Maximum video upload size |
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
