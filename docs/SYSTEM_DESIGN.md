# System Design

**Product:** Taleem For All · **Version:** 1.0 · **Date:** November 2026
**Related:** [PRD](PRD.md) · [TRD](TRD.md)

---

## 1. Design principles

1. **Light pages first.** Server-rendered HTML, tiny CSS, almost no JavaScript, so it works on cheap phones over 2G/3G.
2. **Boring, cheap infrastructure.** One Django monolith, one database, one worker, object storage. Scale out later.
3. **Human review at every trust boundary.** Teachers, videos, payouts and reports are approved by people.
4. **External platforms are optional.** Learning never depends on YouTube, Meta, TikTok or any other platform being up.
5. **Safety by construction.** Only verified teachers can reach children, only children enrolled with them, and every conversation is kept.

## 2. High-level architecture

```mermaid
flowchart LR
  subgraph Clients
    S[Student phone<br/>PWA + service worker]
    T[Teacher phone / laptop<br/>recorder]
    A[Reviewer / admin<br/>Django admin]
  end

  subgraph Platform["Platform (our servers)"]
    N[nginx<br/>TLS, static, X-Accel]
    W[Django app<br/>gunicorn]
    DB[(PostgreSQL)]
    PM[(Private media<br/>CNIC, docs, messages)]
    M[(Public media<br/>lesson audio/video)]
    Q[publish_videos worker]
  end

  subgraph External
    LK[LiveKit SFU<br/>+ egress recorder]
    S3[(S3-compatible backup<br/>videos + call recordings)]
    YT[YouTube]
    OV[Vimeo · Dailymotion<br/>Internet Archive]
    SO[Facebook · Instagram · TikTok]
  end

  S & T & A --> N --> W
  W --> DB
  W --> PM
  W --> M
  Q --> DB
  Q --> M
  Q --> YT & OV & SO & S3
  W -- create room / tokens --> LK
  S & T -- WebRTC media --> LK
  LK -- recordings --> S3
  S -. embedded players .-> YT & OV
```

## 3. Components

| Component | Tech | Responsibility | Scaling |
|---|---|---|---|
| Web app | Django 5.2 + gunicorn | All pages, forms, admin, auth, business rules | Stateless; add instances behind nginx/load balancer |
| Database | PostgreSQL | All structured data, queues (publications) | Vertical first; read replica for reports |
| Public media | Disk → object storage + CDN | Lesson audio and approved lesson videos | CDN |
| Private media | Disk (`PRIVATE_MEDIA_ROOT`) → private bucket | CNIC, credentials, intro videos, message media (identity documents encrypted with Fernet) | Bucket; served via signed URL or X-Accel |
| Worker | `manage.py publish_videos --loop` | Upload approved videos to platforms and backup, retries | Run N workers; rows are claimed atomically |
| LiveKit | LiveKit server + egress | 1:1 audio/video calls; records every room to S3 | LiveKit Cloud or more SFU nodes |
| Backup store | S3 / R2 / B2 | Private copy of every approved video; call recordings | Managed |
| Service worker | `sw.js` | Network-first caching of opened pages and media | Client side |

## 4. Data model

```mermaid
erDiagram
  USER ||--o| TEACHER_PROFILE : has
  TEACHER_PROFILE ||--o{ CREDENTIAL : lists
  TEACHER_PROFILE ||--o{ POLICE_CERTIFICATE : renews
  TEACHER_PROFILE ||--o{ APPEAL : appeals
  USER ||--o| GUARDIAN_CONSENT : "child has"
  USER ||--o| STAFF_TWO_FACTOR : "staff has"
  USER ||--o{ COURSE : teaches
  COURSE ||--o{ LESSON : contains
  USER ||--o{ ENROLLMENT : joins
  COURSE ||--o{ ENROLLMENT : has
  ENROLLMENT ||--o{ LESSON_PROGRESS : tracks
  LESSON ||--o{ LESSON_PROGRESS : completed_in
  LESSON ||--o{ VIDEO_PUBLICATION : published_as
  SPONSOR_FUND ||--o{ TEACHER_EARNING : funds
  ENROLLMENT ||--o{ TEACHER_EARNING : rewards
  LESSON ||--o{ TEACHER_EARNING : pays_for_video
  USER ||--o{ TEACHER_EARNING : earns
  USER ||--o{ PAYOUT_REQUEST : requests
  USER ||--o{ CONVERSATION : "teacher / student"
  CONVERSATION ||--o{ MESSAGE : contains
  CONVERSATION ||--o{ CALL : contains
  CALL ||--o| MESSAGE : announced_by
  MESSAGE ||--o{ SAFEGUARDING_CASE : reported_in
  COURSE ||--o{ QUESTION : tests
  LESSON ||--o{ QUESTION : quizzes
  QUESTION ||--o{ CHOICE : offers
  ENROLLMENT ||--o{ ATTEMPT : takes
  ENROLLMENT ||--o| COURSE_RATING : rates

  USER { int id string role string phone string district string preferred_language int birth_year datetime accepted_terms_at }
  TEACHER_PROFILE { string legal_name string cnic_encrypted string cnic_hash string gender file cnic_front file cnic_back file intro_video int intro_video_seconds bool consent_social_media datetime agreement_accepted_at string status }
  POLICE_CERTIFICATE { file document date issued_on string status }
  APPEAL { string kind datetime decision_at text text file document string status text decision_note }
  SCREENING_TERM { string term string category bool active }
  GUARDIAN_CONSENT { string guardian_name string relation string guardian_phone bool female_teachers_only bool guardian_present_on_calls string status datetime revoked_at }
  STAFF_TWO_FACTOR { string secret datetime confirmed_at int last_step }
  SAFEGUARDING_CASE { string severity string status bool teacher_suspended datetime review_due_at string referred_to string referral_reference }
  CREDENTIAL { string kind string title string institution int year file document }
  COURSE { string title string language string subject string level int price_pkr bool is_published string review_status bool changed_since_review }
  QUESTION { string text file image file audio int order }
  CHOICE { string text file image bool is_correct }
  ATTEMPT { string kind int score int total bool passed json answers }
  COURSE_RATING { int stars text comment }
  LESSON { int order string title text body url video_url file video_file string video_status bool own_content_confirmed bool shows_child file child_consent_form bool copyright_checked file audio }
  ENROLLMENT { string status string payment_reference datetime completed_at }
  VIDEO_PUBLICATION { string platform string source_file string status string external_id string url int attempts datetime next_attempt_at }
  SPONSOR_FUND { string sponsor_name int amount_pkr int balance_pkr }
  TEACHER_EARNING { string source string status int amount_pkr }
  PAYOUT_REQUEST { int amount_pkr string method string account_number string status }
  CONVERSATION { datetime created_at }
  MESSAGE { string kind text text file media bool flagged string screening datetime read_at }
  CALL { string kind string room_name string recording_path bool guardian_required datetime guardian_confirmed_at datetime ended_at }
```

Key constraints: one enrollment per (student, course); one progress row per (enrollment, lesson); one earning per
(enrollment, source) and per (lesson, source); one publication per (lesson, platform, source_file); one
conversation per (teacher, student); CNIC unique (through its keyed hash); one appeal per (profile, kind, decision).

### Status machines

```mermaid
stateDiagram-v2
  direction LR
  state "Teacher profile" as TP {
    [*] --> draft
    draft --> submitted: all items present
    submitted --> approved: reviewer
    submitted --> rejected: reviewer + note
    rejected --> submitted
    approved --> suspended: serious report / reviewer
    suspended --> approved: case not upheld / appeal granted
    rejected --> submitted: appeal granted
  }
```

```mermaid
stateDiagram-v2
  direction LR
  state "Lesson video" as LV {
    [*] --> none
    none --> pending: upload / record
    pending --> approved: reviewer (pay + queue)
    pending --> rejected: reviewer + note
    approved --> pending: video replaced
    rejected --> pending: new upload
  }
```

```mermaid
stateDiagram-v2
  direction LR
  state "Video publication" as VP {
    [*] --> queued
    queued --> uploading: worker claims
    uploading --> published
    uploading --> failed: error (backoff)
    failed --> uploading: retry (≤ 6)
    queued --> cancelled: replaced / consent withdrawn / admin
    failed --> cancelled
    uploading --> failed: stuck > 8 h
  }
```

## 5. Key flows

### 5.1 Learning and completion reward

```mermaid
sequenceDiagram
  actor Child
  participant App as Django
  participant DB
  Child->>App: POST /courses/{id}/enroll
  App->>DB: Enrollment(active if free, else awaiting_payment)
  loop each lesson
    Child->>App: GET /lessons/{id}
    Child->>App: POST /lessons/{id}/complete
    App->>DB: LessonProgress get_or_create
  end
  App->>DB: all lessons done → set completed_at (once)
  App->>DB: BEGIN, lock oldest SponsorFund with balance ≥ reward
  alt funds available
    App->>DB: debit fund, TeacherEarning(available)
  else no funds
    App->>DB: TeacherEarning(awaiting_funds)
  end
  App->>DB: COMMIT
  Note over App,DB: When admin adds a fund, waiting earnings are settled oldest-first.
```

### 5.2 Teacher verification

```mermaid
sequenceDiagram
  actor Teacher
  participant App as Django
  participant FF as ffprobe
  participant PM as Private storage
  actor Reviewer
  Teacher->>App: POST onboarding (CNIC, photos, credentials, intro video)
  App->>FF: measure intro video length
  FF-->>App: seconds (must be 300–600)
  App->>PM: store files as teachers/<uid>/<uuid>.<ext>
  Teacher->>App: POST submit (only if nothing missing)
  Reviewer->>App: Admin → Teacher profiles (Under review)
  App->>PM: /private/... (permission checked)
  Reviewer->>App: Approve / Reject with note
  Note over App: is_verified_teacher gates publishing, payouts, messaging
```

### 5.3 Video review, payment and multi-platform publishing

```mermaid
sequenceDiagram
  actor Teacher
  participant App as Django
  actor Reviewer
  participant DB
  participant Wk as Worker
  participant P as Platforms
  Teacher->>App: record / upload lesson video
  App->>DB: Lesson.video_status = pending
  Reviewer->>App: "Approve video: pay teacher and publish"
  App->>DB: one transaction: approved, TeacherEarning(video), VideoPublication per enabled platform (social only with consent)
  loop every minute / 5 minutes
    Wk->>DB: UPDATE status=uploading WHERE id=? AND status IN (queued, failed due)
    Wk->>Wk: check still approved, same file, consent
    Wk->>Wk: ffmpeg → MP4 (Facebook / Instagram / TikTok)
    Wk->>P: upload (resumable / chunked)
    alt success
      Wk->>DB: published, external_id, url
    else error
      Wk->>DB: failed, attempts+1, next_attempt_at = now + 5·2^(n-1) min
    end
  end
  Note over App: Lesson page shows first published of YouTube → Vimeo → Dailymotion → Internet Archive, plus fallback links and own file
```

### 5.4 Messages and recorded calls

```mermaid
sequenceDiagram
  actor Student
  participant App as Django
  participant LK as LiveKit
  participant S3 as Backup bucket
  actor Teacher
  Student->>App: GET /messages/with/{teacher}
  App->>App: can_message? (teacher verified, student enrolled)
  Student->>App: POST text / voice / video message
  App->>App: store in private storage (no delete)
  Student->>App: POST /messages/{id}/call (video)
  App->>LK: CreateRoom(max 2, auto-egress MP4 → S3 path)
  LK->>S3: recording starts with the room
  App-->>Student: call page + join token (JWT, 1 room)
  Teacher->>App: opens conversation → "Join call"
  Student->>LK: WebRTC
  Teacher->>LK: WebRTC
  Student->>App: POST end
  App->>LK: DeleteRoom → recording finalised
  Note over App,S3: Reviewers open a 15-min presigned link to the recording
```

### 5.5 Payouts

Teacher requests payout → row lock on teacher → balance check (available earnings − non-rejected payouts) →
`PayoutRequest(requested)` → finance reviewer pays via JazzCash/Easypaisa/bank → marks paid (or rejected, which
returns the amount to the balance).

## 6. Storage layout

| Data | Location | Access |
|---|---|---|
| Lesson audio, approved lesson videos | `MEDIA_ROOT/lessons/{audio,video}/` → public bucket + CDN | Public (pending videos are not linked; ⏳ move pending videos to private storage) |
| CNIC, credentials, intro videos | `PRIVATE_MEDIA_ROOT/teachers/<user_id>/` | Owner; staff with `teachers.view_teacherprofile` |
| Message voice/video | `PRIVATE_MEDIA_ROOT/messages/<conversation_id>/` | Participants; staff with `messaging.view_message` |
| Child consent forms (lesson videos) | `PRIVATE_MEDIA_ROOT/consents/<teacher_id>/` | Owner; staff with `courses.change_lesson` |
| Video backups | `s3://<bucket>/lesson-videos/course-<id>/lesson-<id>/` | Staff only |
| Call recordings | `s3://<bucket>/call-recordings/<conversation_id>/<room>.{mp4,ogg}` | Staff with `messaging.view_call`, 15-min presigned URL |
| Rotating OAuth tokens | `videos_platformtoken` table | Server only (not in admin) |

## 7. Security model

```mermaid
flowchart TB
  anon[Anonymous] -->|browse published courses| pub[Public pages]
  stu[Student] -->|active enrollment| lessons[Lessons]
  stu -->|enrolled + guardian consent + female-only rule| conv[Conversations & calls]
  tch[Teacher] -->|own courses only| edit[Course / lesson editing]
  vt[Verified teacher] --> publish[Publish, payouts, contact students]
  staff[Staff + 2FA code + permission] --> review[Admin queues, private files, recordings]
```

- Authorisation is checked in views (ownership, enrollment, participant, `is_verified_teacher`) and in the private
  file view (path prefix → owner/participant/permission).
- Staff must enter an authenticator (TOTP) code after every login before any page works (`StaffTwoFactorMiddleware`).
- A serious report suspends the teacher immediately (messaging, calls, courses, publishing, payouts) until reviewed.
- Files get random names; extensions and sizes are validated.
- External platform credentials are environment variables; only rotating tokens are in the database.
- Children are never linked to 13+ platforms; social publishing requires teacher consent and is re-checked before upload.

## 8. Capacity estimates (year 1)

| Item | Assumption | Estimate |
|---|---|---|
| Users | 50k students, 1k teachers | ~50 MB DB for users |
| Lessons | 1k teachers × 20 lessons | 20k lessons |
| Lesson video storage | 50% have a 10-min video at 350 kbps (~26 MB) | ~260 GB, ×2 with backup ≈ 0.5 TB |
| Video delivery | Mostly via YouTube embed | Own CDN egress small (fallback only) |
| Messages | 15k active learners × 4 messages/month, 30% voice (~100 KB), 5% video (~8 MB) | ~6 GB/month |
| Calls | 2,000 call-hours/month, 60% audio | Recordings ≈ 2000×(0.4×180 MB + 0.6×15 MB) ≈ 160 GB/month |
| Uploads to platforms | 10k videos/year × 8 platforms | ~220 uploads/day; YouTube quota increase required |
| Web traffic | 15k MAU × 30 page views/day peak | ~5 req/s average, ~50 req/s peak |

Conclusion: one app server, one PostgreSQL instance, one worker and an object-storage bucket handle year 1.
Storage (call recordings) is the main growing cost; the 2-year retention job (`purge_old_messages`) keeps it bounded
(about 4 TB of recordings at this rate).

## 9. Deployment topology

```mermaid
flowchart LR
  U[Users] --> CF[CDN / DNS]
  CF --> NG[nginx<br/>TLS · static · X-Accel]
  NG --> G1[gunicorn ×2-4]
  G1 --> PG[(PostgreSQL<br/>daily backup)]
  G1 --> FS[(Private + public media<br/>or buckets)]
  WK[worker: publish_videos --loop] --> PG
  WK --> FS
  G1 --> LKC[LiveKit Cloud or self-hosted<br/>+ TURN 443]
  LKC --> B[(Backup bucket)]
  WK --> B
```

Launch: a single VPS (2 vCPU, 4 GB) in a nearby region (e.g. Middle East / Singapore) or a Pakistani data centre,
plus managed object storage. LiveKit Cloud at first (no media server to operate), self-hosted later if cheaper.

## 10. Failure modes

| Failure | Effect | Handling |
|---|---|---|
| YouTube/Meta/TikTok API down or quota exceeded | Publication delayed | Backoff retries; admin retry; other platforms unaffected |
| YouTube blocked in Pakistan | Main player fails | Fallback players (Vimeo, Dailymotion, Internet Archive) and own file |
| Worker crashes mid-upload | Row stuck `uploading` | Reset after 8 h, retried |
| Sponsor funds empty | Rewards not paid | Saved as awaiting funds; settled automatically later |
| LiveKit unavailable | Calls cannot start | Room creation error shown; messaging still works |
| Recording upload fails in LiveKit egress | Unrecorded call | ⏳ Egress webhook to mark calls without recording and alert reviewers |
| ffmpeg missing | Social uploads of non-MP4 fail; intro length unchecked | Clear error; reviewer checks length; install ffmpeg (OPS-3) |
| Network drops on child's phone | Lesson interrupted | Service worker serves cached pages |
| Double clicks / concurrent requests | Duplicate rewards or payouts | Unique constraints, row locks, idempotent `get_or_create` |

## 11. Design decisions and trade-offs

| Decision | Alternatives | Why |
|---|---|---|
| Django monolith with server-rendered pages | SPA + API, native apps | Lightest pages for low-end phones; admin gives review tools for free; small team |
| DB-backed queue + cron/loop worker | Celery + Redis, cloud queues | No extra infrastructure; volumes are low; atomic claim is enough |
| YouTube as main player, own copies as fallback | Self-host all video | YouTube has adaptive bitrate and free bandwidth; fallbacks cover blocking |
| LiveKit with auto-egress for calls | Jitsi, Twilio, peer-to-peer WebRTC | Open source, 1:1 rooms, recording starts with the room (no gaps), cloud or self-host |
| Recorded async voice/video messages | Only live calls | Works on poor connections; naturally recorded; suits children who share phones |
| Manual review everywhere | Automated moderation | Accuracy and trust at pilot scale; automation planned as a pre-filter |
| Results-based teacher pay (completions + approved videos) | Salaries, per-view pay | Aligns pay with learning; transparent for sponsors |
| Social platforms opt-in per teacher, never shown to children | Publish everywhere | Teacher privacy; platforms' 13+ rules |
| Ad revenue only from external platforms (YouTube, Dailymotion), shared by views | Ads on own pages | Children's safety and data costs; YouTube already handles child-directed ad rules |

## 12. Evolution path

1. **Launch:** PostgreSQL, object storage + CDN, X-Accel for private files, CI, Sentry, quizzes, guardian accounts.
2. **Growth:** notifications (WebPush/SMS), WebSocket/polling for messages, LiveKit webhooks, sponsor dashboard,
   online payments and automatic payouts.
3. **Scale:** separate worker pool for ffmpeg, read replica for reporting, speech-to-text screening of recordings,
   IVR lessons for basic phones, Android wrapper app.
