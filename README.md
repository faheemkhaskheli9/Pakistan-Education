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
| Student | Sign up, browse/filter courses by language, subject and level, join, study lessons (text, audio, video), track progress, message and call their teachers |
| Teacher | Sign up, create courses and lessons, upload audio, record or upload video lectures, add YouTube links, see students and completions, view earnings, request payout to JazzCash / Easypaisa / bank |
| Admin | Verify teachers (CNIC, credentials, intro video), review all messages and call recordings, review and approve teacher videos (approval pays the teacher), record sponsor funds, confirm paid enrollments, approve payouts (Django admin) |

### Teacher verification (onboarding)

Teachers fill in **Dashboard → Open verification form**:

1. Identity: full name as on CNIC, CNIC number (validated, unique), CNIC front and back photos.
2. Educational credentials: every degree/certificate/training with institution, year and a scan or photo.
3. Introduction video, **5 to 10 minutes**, recorded in the browser (stops automatically at 10 minutes) or uploaded.
   Length is measured on the server with `ffprobe` (install `ffmpeg` on the server); without it, the length the
   browser reports is used and the reviewer checks it.
4. Submit for review. The profile is locked while under review.

Reviewers use Admin → Teacher profiles (filter "Under review"), open the documents and video, then
"Approve" or write a review note and "Reject" (the teacher sees the note and can resubmit).

Until verified, a teacher can prepare draft courses but **cannot publish courses, request payouts, or contact students**.

### Messages and calls (recorded for review)

- A student can contact the teacher of a course they joined ("Ask the teacher"); a teacher can contact students
  enrolled in their courses (Course → Students). Nobody else can start a conversation.
- **Text, voice messages and video messages** (recorded in the browser, low bitrate) are stored permanently;
  users cannot delete them. Either side can **report** a message.
- **Live audio/video calls** use [LiveKit](https://livekit.io) (open source; self-host or LiveKit Cloud). Every call
  room is created with automatic recording, so the whole call is saved to the backup bucket from the first second.
  Both sides see "This call is being recorded". Max 2 people per call.
- Reviewers: Admin → Conversations shows each conversation with all messages (playable), calls and a
  "Play recording" link (15-minute signed link). Admin → Messages → filter "Flagged" for reported messages.

Calls need `LIVEKIT_URL` (wss://…), `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` and the `BACKUP_S3_*` bucket. Without
them, calls are hidden and text/voice/video messages still work. `CALL_MAX_MINUTES` (60) limits call length.

### Private files

CNIC images, credentials, intro videos and message media are saved in `PRIVATE_MEDIA_ROOT` (not public media) and
served only through `/private/…` to the owner, the conversation participants, or staff with the matching
permission. Grant reviewers only the permissions they need (e.g. "Can view teacher profile", "Can view message").

### Video lessons

- **YouTube**: paste any YouTube link (watch, youtu.be, shorts); it is embedded with privacy-enhanced mode.
- **Record in browser**: on the lesson form, "Record with camera" (phones too) or "Record screen" (desktop, with microphone). Recorded at low bitrate so uploads and playback work on mobile data.
- **Upload**: mp4, webm, 3gp, mov, mkv up to `MAX_VIDEO_UPLOAD_MB`.
- **Review and payment**: uploaded/recorded videos stay hidden from students until an admin approves them
  (Admin → Lessons → filter "Waiting for review" → "Approve video: pay teacher and publish"). Approval pays
  `VIDEO_LESSON_REWARD_PKR` from sponsor funds, once per lesson. Replacing a video sends it for review again but is not paid twice.
  To reject, set the status to "Rejected" and write a review note; the teacher sees it and can re-upload.

### Video publishing (YouTube, other platforms, backup)

Nothing is uploaded anywhere before the manual review. After approval:

```
teacher uploads/records ──► review queue ──► admin approves ──► teacher paid
                                                   │
                                                   ▼  publish_videos worker
                      ┌──────────────┬─────────────┴────┬─────────────────────┐
                   YouTube         Vimeo        Internet Archive     Private S3 backup
                 (main player)  (fallback)   (fallback, permanent)  (R2 / B2 / S3 / Wasabi)
```

- Students see the YouTube player with links to the other copies ("Video not playing? Watch on: …") and to the
  file on this site, so lessons keep working if one site is slow or blocked.
- A platform is used only when its credentials are set; leave any out to skip it.
- Failed uploads retry with backoff (5, 10, 20 … minutes, 6 attempts). Admin → Video publications shows status,
  links and errors, with "Retry now" and "Cancel upload".
- If a teacher replaces a video, the old queued uploads are cancelled and the new video waits for a new review.
- Teachers see each platform's status on the lesson edit page.

Run the worker every few minutes (cron or a long-running process):

```bash
*/5 * * * * cd /srv/app && .venv/bin/python manage.py publish_videos     # cron
python manage.py publish_videos --loop                                    # or keep running
```

**Platform setup**

| Platform | Variables | How to get them |
|---|---|---|
| YouTube | `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`, `YOUTUBE_PRIVACY` (`public`), `YOUTUBE_MADE_FOR_KIDS` (`1`) | Google Cloud project → enable *YouTube Data API v3* → OAuth client (Desktop app). Then run `python manage.py youtube_auth` on a computer with a browser, sign in with the platform's channel, copy the printed refresh token. |
| Vimeo | `VIMEO_ACCESS_TOKEN`, `VIMEO_PRIVACY` (`anybody`) | developer.vimeo.com → create app → personal access token with *upload*, *edit* scopes. |
| Internet Archive | `ARCHIVE_ORG_ACCESS_KEY`, `ARCHIVE_ORG_SECRET_KEY`, `ARCHIVE_ORG_COLLECTION`, `ARCHIVE_ORG_PREFIX` | archive.org account → https://archive.org/account/s3.php. Uploads are public and permanent. |
| Backup (S3-compatible) | `BACKUP_S3_BUCKET`, `BACKUP_S3_ENDPOINT_URL`, `BACKUP_S3_REGION`, `BACKUP_S3_ACCESS_KEY_ID`, `BACKUP_S3_SECRET_ACCESS_KEY`, `BACKUP_S3_PREFIX` | Any private bucket. Cloudflare R2 or Backblaze B2 are the cheapest. Leave endpoint empty for AWS S3. |

Also set `SITE_URL` (e.g. `https://example.org`) so video descriptions link back to the course.

**YouTube limits to know before launch**

- **Quota**: the default 10,000 units/day allows about 6 uploads per day. Request a quota increase in Google Cloud
  (free, needs a short form). Until then extra uploads simply wait and retry.
- **API audit**: videos uploaded by a new, unaudited API project are locked as *private*. Apply for the YouTube API
  compliance audit before going public.
- **Made for kids**: uploads are marked "made for kids" (required by YouTube for children's content). This disables
  comments and personalised ads on those videos.

To add another platform (e.g. Dailymotion, Facebook), write a publisher class in `videos/publishers.py` with
`is_configured()` and `publish(lesson, file, size)`, and add it to `PUBLISHERS`.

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
videos/     publishing approved videos to YouTube, Vimeo, Internet Archive, S3 backup
teachers/   teacher verification: CNIC, credentials, intro video
messaging/  teacher–student text, voice, video messages and recorded LiveKit calls
locale/ur/  Urdu interface translation
templates/  pages (RTL aware) and offline service worker
docs/       revenue model and roadmap
```

## Next steps

See [docs/ROADMAP.md](docs/ROADMAP.md).
