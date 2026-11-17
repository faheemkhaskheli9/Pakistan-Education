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
| Guardian | Give or withdraw consent for their child to message and call teachers; choose female teachers only |
| Admin | Verify teachers (CNIC, police certificate, credentials, intro video), handle safeguarding cases, review all messages and call recordings, review and approve teacher videos (approval pays the teacher), record sponsor funds, confirm paid enrollments, approve payouts (Django admin) |

### Teacher verification (onboarding)

Teachers fill in **Dashboard → Open verification form**:

1. Identity: full name as on CNIC, CNIC number (validated, unique), gender (checked against the CNIC), CNIC front
   and back photos, and a **police character certificate** less than 2 years old (renewed every 2 years).
2. Educational credentials: every degree/certificate/training with institution, year and a scan or photo.
3. Introduction video, **5 to 10 minutes**, recorded in the browser (stops automatically at 10 minutes) or uploaded.
   Length is measured on the server with `ffprobe` (install `ffmpeg` on the server); without it, the length the
   browser reports is used and the reviewer checks it.
4. Accept the teacher agreement and child safety code of conduct, then submit for review. The profile is locked
   while under review.

Reviewers use Admin → Teacher profiles (filter "Under review"), open the documents and video, then
"Approve" or write a review note and "Reject" (the teacher sees the note and can resubmit).

**Appeals**: a rejected or suspended teacher can appeal once per decision, within `APPEAL_WINDOW_DAYS` (30), from
the verification page. Admin → Appeals: a reviewer other than the one who made the decision grants (lifts the
suspension, or sends the profile back to review) or writes a note and denies. A suspension appeal cannot be granted
while a safeguarding case about the teacher is open or referred.

Until verified, a teacher can prepare draft courses but **cannot publish courses, request payouts, or contact students**.
The same applies when the police certificate expires or the teacher is suspended. Renewed certificates appear in
Admin → Police certificates (filter "Under review").

### Child safety

- **Guardian consent**: students under 18 (or with no year of birth) can message or call a teacher only after a
  parent or guardian fills in Menu → Guardian consent **and our team confirms it**. The form is filled in on the
  child's account, so it starts as "Waiting for confirmation". Staff (or a field partner) call the guardian, or
  check in person, write a note, then use Admin → Guardian consents → "Confirm". Rules:
  - the guardian number cannot be any teacher's or staff member's number; numbers used for many children
    (`GUARDIAN_PHONE_REVIEW_LIMIT`, 4) are highlighted;
  - adding "female teachers only" or "a guardian must be with the child during calls" works at once; turning either
    off, changing the guardian or number, or giving consent again after withdrawing needs a new confirmation;
  - optional SMS code: set `SMS_BACKEND` to a function `send(phone, text)` for your SMS provider; the guardian's
    code must then be entered before staff can confirm.

  Checked on the server for every message, call start and call join.
- **Call hours**: calls only between `CALL_HOURS_START` and `CALL_HOURS_END` (8:00–20:00).
- **Guardian present**: when the guardian chose it, the child must tick "My parent or guardian is with me now" before
  starting or joining each call (saved on the call for reviewers); the teacher is asked to greet the guardian.
- **Screening**: new messages with words about contact details, meeting, photos, money or secrecy (English, Roman Urdu,
  Urdu; plus phone numbers, e-mails and @handles) are marked for review, never blocked. Admin → Messages → filter
  "Automatic screening: Needs review"; actions "Screening reviewed: no concern" or "Open a safeguarding case". Staff
  add words in Admin → Screening terms.
- **Reports**: every report opens a case in Admin → Safeguarding cases, due within 24 hours. Call notices can be
  reported too (the report is about the other person on the call). A **serious** report about a teacher suspends
  the teacher at once: courses are hidden, lessons closed, all their calls ended, uploads cancelled (the worker also
  refuses them) and payouts held. Reviewers uphold the case, refer it (police / FIA, with complaint number), or mark
  it not upheld, which lifts the suspension unless another open serious case or a reviewer's own suspension keeps
  it. Lifting restores the status the profile had before. Teacher status is changed only with the admin actions.
- **Video review**: teachers confirm the video is their own work (changing that, or the child consent details, sends
  the video back for review); if a child appears they upload the signed
  [child consent form](/legal/child-consent/). The approve action records the reviewer's copyright check and refuses
  videos with a missing consent form or an unverified/suspended teacher.
- **Legal pages** (Urdu and English, drafts for lawyer review): `/legal/terms/`, `/legal/privacy/`,
  `/legal/safeguarding/`, `/legal/teacher-agreement/`, `/legal/child-consent/`. Sign-up requires accepting the terms.

### Staff two-step login

Every staff account (and any account with a permission or superuser rights) must enter a 6-digit code from an
authenticator app after logging in. The setup key is never shown in the browser: on the server run
`python manage.py two_factor_setup <username>` and give the key to the person directly (the same command resets a
lost phone). Five wrong codes lock the account's codes for 15 minutes, across logins.

### Scheduled jobs

- `python manage.py publish_videos --loop` (or cron every 5 minutes): uploads approved videos.
- `python manage.py end_calls` every minute (cron): ends calls past `CALL_MAX_MINUTES`, outside call hours, or no
  longer allowed (consent withdrawn, teacher suspended). Join links also expire at the end of call hours.
- `python manage.py purge_old_messages` daily: deletes messages, their files, ended calls and their recordings older
  than `MESSAGE_RETENTION_DAYS` (2 years). Conversations with any safeguarding report are kept. `--dry-run` counts only.

### Upgrading an existing database

After `migrate`, teachers verified before police certificates were required are **not active** until they upload a
certificate (Teacher verification page → Renew) and a reviewer accepts it in Admin → Police certificates. Gender is
filled in from the CNIC. Students without a year of birth need guardian consent before messaging or calls, and existing consents wait for
staff confirmation. Courses already published count as reviewed; unpublished ones need a review before
publishing. CNIC numbers are encrypted by the migration; set `ENCRYPTION_KEYS` and `ENCRYPTION_INDEX_KEY`, then run
`python manage.py encrypt_private_data` to encrypt identity documents saved before (they are still served until then).

### Messages and calls (recorded for review)

- A student can contact the teacher of a course they joined ("Ask the teacher"); a teacher can contact students
  enrolled in their courses (Course → Students). Nobody else can start a conversation.
- **Text, voice messages and video messages** (recorded in the browser, low bitrate) are kept for 2 years
  (longer when reported); users cannot delete them. Either side can **report** a message.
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

**Encryption at rest**: CNIC numbers, CNIC photos, credentials, police certificates, appeal documents and child
consent forms are encrypted (Fernet). Admin search finds a teacher by the exact 13-digit CNIC. Generate keys with
`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`:
- `ENCRYPTION_KEYS`: comma-separated, newest first. To rotate, put a new key first, run
  `python manage.py encrypt_private_data`, then remove the old key.
- `ENCRYPTION_INDEX_KEY`: any long random string, never changed (it makes the CNIC searchable).

Keep both keys outside the server backups. Without them (development only) a key is derived from `SECRET_KEY`; the
app refuses to start in staging or production without them.

### Quizzes, tests and ratings

- **Lesson quiz** (Lesson → Quiz): multiple-choice questions with text, pictures and a recorded spoken question for
  children who cannot read. Students must get `QUIZ_PASS_PERCENT` (70%) right to finish the lesson; they can retry.
- **Course test** (Course → Course test): the same questions are taken once before the first lesson and once after
  the last. The teacher dashboard shows the share of students who scored higher afterwards.
- **Ratings**: after finishing a lesson, students give 1–5 stars and an optional comment. The average is public; the
  comment is seen only by the teacher and staff. Admin → Teacher profiles → "needs re-review" lists teachers with a
  low average (`RATING_REREVIEW_BELOW`, `RATING_REREVIEW_MIN_COUNT`) or an upheld safeguarding case.
- **Course review**: ticking "Publish" the first time sends the course to Admin → Courses ("Waiting for review").
  Staff approve (publishes it) or send it back with a note. Edits after approval are flagged "changed since review"
  for spot checks.

### Video lessons

- **YouTube**: paste any YouTube link (watch, youtu.be, shorts); it is embedded with privacy-enhanced mode.
- **Record in browser**: on the lesson form, "Record with camera" (phones too) or "Record screen" (desktop, with microphone). Recorded at low bitrate so uploads and playback work on mobile data.
- **Upload**: mp4, webm, 3gp, mov, mkv up to `MAX_VIDEO_UPLOAD_MB`.
- **Review and payment**: uploaded/recorded videos stay hidden from students until an admin approves them
  (Admin → Lessons → filter "Waiting for review" → "Approve video: pay teacher and publish"). Approval pays
  `VIDEO_LESSON_REWARD_PKR` from sponsor funds, once per lesson. Replacing a video sends it for review again but is not paid twice.
  To reject, set the status to "Rejected" and write a review note; the teacher sees it and can re-upload.

### Video publishing (YouTube, Facebook, Instagram, TikTok, other platforms, backup)

Nothing is uploaded anywhere before the manual review. After approval:

```
teacher uploads/records ──► review queue ──► admin approves ──► teacher paid
                                                   │  publish_videos worker
     ┌─────────────┬──────────┬─────────────┬──────┴───────┬───────────┬───────────┬──────────┐
  YouTube        Vimeo   Dailymotion   Internet Archive   Facebook   Instagram    TikTok   S3 backup
  (main player)  ── fallback players for students ──      ── social, teacher consent only ──  (private)
```

- Students see the YouTube player with links to the other video-site copies ("Video not playing? Watch on: …")
  and to the file on this site, so lessons keep working if one site is slow or blocked.
- **Facebook, Instagram and TikTok** are for reaching parents, teachers and the community. They are 13+ apps, so:
  they are used only if the teacher ticked "share my approved lesson videos on Facebook, Instagram and TikTok"
  (on the verification page, changeable any time; unticking cancels uploads not yet done), and children's lesson
  pages never link to them.
- Videos are converted to MP4 (H.264/AAC, max 1280 px wide) with `ffmpeg` for Facebook, Instagram and TikTok.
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
| Dailymotion | `DAILYMOTION_CLIENT_ID`, `DAILYMOTION_CLIENT_SECRET`, `DAILYMOTION_CHANNEL_ID` | Dailymotion Studio → Organization → API keys → private API key with *manage videos*. Videos go to the "school" category marked as made for kids. |
| Facebook Page | `FACEBOOK_PAGE_ID`, `FACEBOOK_PAGE_ACCESS_TOKEN`, `FACEBOOK_GRAPH_VERSION` (`v24.0`) | Meta for Developers app → Page access token (long-lived) with `pages_manage_posts`, `pages_read_engagement`, `publish_video`. Requires Meta app review. |
| Instagram Reels | `INSTAGRAM_USER_ID`, `INSTAGRAM_ACCESS_TOKEN` (optional, defaults to the Page token) | Instagram **Business or Creator** account linked to the Facebook Page; `instagram_content_publish` permission (app review). |
| TikTok | `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_REFRESH_TOKEN`, `TIKTOK_PRIVACY` (`PUBLIC_TO_EVERYONE`) | developers.tiktok.com app with Content Posting API (`video.publish`). Get the first refresh token by signing in once with Login Kit; it rotates and is then kept in the database. |
| Backup (S3-compatible) | `BACKUP_S3_BUCKET`, `BACKUP_S3_ENDPOINT_URL`, `BACKUP_S3_REGION`, `BACKUP_S3_ACCESS_KEY_ID`, `BACKUP_S3_SECRET_ACCESS_KEY`, `BACKUP_S3_PREFIX` | Any private bucket. Cloudflare R2 or Backblaze B2 are the cheapest. Leave endpoint empty for AWS S3. |

Also set `SITE_URL` (e.g. `https://example.org`) so video descriptions link back to the course.

**YouTube limits to know before launch**

- **Quota**: the default 10,000 units/day allows about 6 uploads per day. Request a quota increase in Google Cloud
  (free, needs a short form). Until then extra uploads simply wait and retry.
- **API audit**: videos uploaded by a new, unaudited API project are locked as *private*. Apply for the YouTube API
  compliance audit before going public.
- **Made for kids**: uploads are marked "made for kids" (required by YouTube for children's content). This disables
  comments and personalised ads on those videos.

**Facebook, Instagram, TikTok limits**

- All three need **app review/audit** by Meta or TikTok before posting publicly. Until TikTok audits the app, posts
  are private (`SELF_ONLY`) and there is no public link.
- Instagram Reels and TikTok have length limits (Reels via API up to 15 minutes; TikTok depends on the account,
  often 10 minutes). Longer lectures fail with a clear error in Admin → Video publications.
- TikTok allows a limited number of posts per day per account; extra uploads retry later.

Not automated, because they have no public upload API: Snack Video, Likee, WhatsApp channels. Post those by hand
from the links in Admin → Video publications.

To add another platform, write a publisher class (see `videos/social.py`) with
`is_configured()` and `publish(lesson, file, size)`, and add it to `PUBLISHERS` in `videos/platforms.py`.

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
| `ENVIRONMENT` | `development` | `staging` shows a banner; anything but `production` sends `X-Robots-Tag: noindex` |
| `STAFF_2FA_REQUIRED` | `1` | Staff must pass an authenticator code after login |
| `GUARDIAN_CONSENT_UNDER_AGE` | `18` | Students younger than this need guardian consent to message/call |
| `POLICE_CERTIFICATE_VALID_DAYS` | `730` | Police certificate validity |
| `SAFEGUARDING_REVIEW_HOURS` | `24` | Time to review a report |
| `CALL_HOURS_START` / `CALL_HOURS_END` | `8` / `20` | Hours when calls are allowed |
| `SMS_BACKEND` | empty (off) | Dotted path of `send(phone, text)` for the guardian SMS code; `accounts.sms.console_backend` logs only |
| `GUARDIAN_PHONE_REVIEW_LIMIT` | `4` | Guardian numbers used for this many other children are highlighted |
| `QUIZ_PASS_PERCENT` | `70` | Share of quiz answers needed to finish a lesson |
| `RATING_REREVIEW_BELOW` / `RATING_REREVIEW_MIN_COUNT` | `3.0` / `5` | Low-rating threshold for teacher re-review |
| `MESSAGE_RETENTION_DAYS` | `730` | Messages and call recordings older than this are deleted (reported ones kept) |
| `APPEAL_WINDOW_DAYS` | `30` | Days a rejected or suspended teacher has to appeal |
| `ENCRYPTION_KEYS` / `ENCRYPTION_INDEX_KEY` | empty (dev) | Encryption at rest for CNIC and identity documents; required outside development |

## Project layout

```
accounts/   users with roles, guardian consent, staff two-step login (TOTP)
courses/    courses, lessons, enrollments, progress, teacher tools
earnings/   sponsor funds, teacher earnings, payout requests
videos/     publishing approved videos to YouTube, Vimeo, Internet Archive, S3 backup
teachers/   teacher verification: CNIC (encrypted), police certificate, credentials, intro video, suspension, appeals
messaging/  teacher–student messages, recorded LiveKit calls, safety rules, screening, retention, safeguarding cases
learning/   lesson quizzes, before/after course tests, learning gain, ratings
locale/ur/  Urdu interface translation
templates/  pages (RTL aware) and offline service worker
docs/       revenue model and roadmap
```

## Documentation

- [Product Requirements (PRD)](docs/PRD.md): problem, users, requirements, metrics, risks
- [Technical Requirements (TRD)](docs/TRD.md): stack, module rules, integrations, security, operations, testing
- [System Design](docs/SYSTEM_DESIGN.md): architecture, data model, flows, capacity, failure modes, decisions
- [Revenue Model](docs/REVENUE_MODEL.md) and [Roadmap](docs/ROADMAP.md)
