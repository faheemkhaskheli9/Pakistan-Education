# Technical Requirements Document (TRD)

**Product:** Taleem For All · **Version:** 1.0 · **Date:** November 2026
**Related:** [PRD](PRD.md) · [System Design](SYSTEM_DESIGN.md)

This document turns the PRD into technical requirements: stack, modules, data rules, integrations, security,
performance, operations and testing. ✅ = implemented in this repository, ⏳ = required before/after launch.

---

## 1. Technology stack

| Layer | Choice | Reason |
|---|---|---|
| Language / framework | Python 3.12+, Django 5.2 | Built-in auth, admin (review queues), i18n with RTL, ORM, migrations; large Pakistani developer pool |
| Front end | Server-rendered Django templates, ~4 KB CSS, small vanilla JS (5 KB recorder, call page) | Fast on 2G/3G and cheap phones; no build step |
| Offline | Service worker (network-first, cache fallback), web app manifest | Opened lessons work offline; installable |
| Database | SQLite (dev) → PostgreSQL 15+ (production) ⏳ | Concurrency, `select_for_update`, backups |
| Media | Local disk (dev) → S3-compatible object storage + CDN ⏳ | Cost and scale |
| Private files | `PRIVATE_MEDIA_ROOT`, served through an authorised view | CNIC, credentials, messages |
| Background jobs | `manage.py publish_videos` via cron or `--loop` | No broker needed at launch |
| Video processing | ffmpeg / ffprobe | MP4 conversion, duration checks |
| Real-time calls | LiveKit (self-hosted or LiveKit Cloud), livekit-client 2.23.0 | Open source WebRTC SFU with built-in recording (egress) |
| HTTP clients | `requests`, `boto3` | Platform APIs, S3 |

## 2. Modules (Django apps)

| App | Responsibility |
|---|---|
| `accounts` | Custom `User` with `role`, `phone`, `district`, `preferred_language`; signup/login |
| `courses` | Courses, lessons, enrollments, progress, teacher tools, video review fields, demo seed |
| `earnings` | Sponsor funds, teacher earnings ledger, payout requests, reward logic |
| `teachers` | Teacher verification: profile, CNIC, credentials, intro video, social consent |
| `messaging` | Conversations, messages (text/voice/video), calls, LiveKit client, reporting |
| `learning` | Lesson quizzes, course test (baseline/final), attempts, learning gain, course ratings |
| `videos` | External publishing queue, platform publishers, rotating platform tokens, worker |
| `config` | Settings, URLs, private storage, private media view, ffmpeg helpers |

## 3. Functional technical requirements

### 3.1 Accounts and roles
- TR-ACC-1 ✅ `AUTH_USER_MODEL = accounts.User`; roles `student`, `teacher`, `sponsor`; staff via `is_staff`.
- TR-ACC-2 ✅ Password minimum length 6 (low-literacy users); ⏳ rate-limit login (e.g. django-axes) before launch.
- TR-ACC-3 ✅ `User.is_verified_teacher` = role teacher AND `TeacherProfile.status == approved`; used as the single gate.

### 3.2 Courses and learning
- TR-LRN-1 ✅ Course fields: language (11 codes incl. `skr`, `bal`, `brh`, `hno`, `scl`, `bft`), subject, level, `price_pkr` (0 = free), `is_published`.
- TR-LRN-2 ✅ Enrollment unique per (student, course); status `active` | `awaiting_payment`.
- TR-LRN-3 ✅ `LessonProgress` unique per (enrollment, lesson); course completes when progress count ≥ lesson count; completion is set once.
- TR-LRN-4 ✅ Lesson access: course teacher, or student with active enrollment.
- TR-LRN-5 ✅ YouTube ID parsed from watch / youtu.be / shorts / embed / live URLs (11-char id) and embedded via `youtube-nocookie.com`.
- TR-LRN-6 ✅ Lesson video (`video_file`) visible to students only when `video_status == approved`.

- TR-LRN-7 ✅ Quizzes: `Question` (text, picture and/or recorded audio) with 2–4 `Choice`s (text and/or picture), one correct. Lesson quiz when `lesson` is set; course test when not. Pass mark `QUIZ_PASS_PERCENT` (70); unlimited retries; unanswered = wrong; a choice from another question never counts. A lesson with a quiz is completed only by passing it.
- TR-LRN-8 ✅ Course test: one `baseline` attempt before the first lesson (required only if the student has not started the lessons) and one `final` attempt after completion (unique per enrollment and kind). Learning gain = share of students with both tests whose final percent > baseline percent.
- TR-LRN-9 ✅ Course review: `review_status` draft → pending (teacher ticks Publish) → approved (staff action publishes; teacher must be verified) | rejected (note). Approved courses can be unpublished/republished without a new review. Lesson, quiz or course edits after approval set `changed_since_review` for spot checks.
- TR-LRN-10 ✅ Ratings: one per enrollment, 1–5 stars, after at least one finished lesson; public average and count; comments visible only to the teacher (admin) and staff. Re-review filter: average < `RATING_REREVIEW_BELOW` (3.0) with ≥ `RATING_REREVIEW_MIN_COUNT` (5) ratings, or an upheld safeguarding case.

### 3.3 Teacher verification
- TR-VER-1 ✅ CNIC normalised to `#####-#######-#`, unique (nullable) through `cnic_hash`.
- TR-VER-2 ✅ Documents: pdf, jpg, jpeg, png, webp, ≤ `MAX_DOCUMENT_UPLOAD_MB` (10). Videos: mp4, webm, 3gp, mov, mkv, ≤ `MAX_VIDEO_UPLOAD_MB` (300).
- TR-VER-3 ✅ Intro video duration 300–600 s. Measured with ffprobe on upload; if ffprobe is missing, the browser-reported length is used and the reviewer verifies.
- TR-VER-4 ✅ Status machine: `draft → submitted → approved | rejected`, `rejected → submitted`, `approved ↔ suspended`. Editable only in `draft`/`rejected`. Submission requires `missing_items() == []` (now also gender, police certificate and accepted teacher agreement).
- TR-VER-5 ✅ Stored under `PRIVATE_MEDIA_ROOT/teachers/<user_id>/<uuid>.<ext>` (random names, no original file names).
- TR-VER-7 ✅ Police character certificate (`PoliceCertificate`): issue date ≤ 2 years old (`POLICE_CERTIFICATE_VALID_DAYS` = 730). Approving a profile accepts the pending certificate; renewals are accepted separately. `is_verified_teacher` = approved AND an accepted, unexpired certificate.
- TR-VER-8 ✅ Gender required and checked against the CNIC last digit (even = female, odd = male).
- TR-VER-9 ✅ Suspension (`teachers.services.suspend`): status `suspended` (previous status saved and restored on lift), courses unpublished, queued/failed/uploading publications cancelled and refused by the worker, all the teacher's calls ended, lessons closed to students, payouts held in admin. Status is read-only in admin; only actions change it. Approval accepts only certificates uploaded before submission; renewals only for approved teachers.
- TR-VER-6 ✅ Encryption at rest (`config/crypto.py`): CNIC stored as `enc1:` + Fernet token (`EncryptedTextField`); `cnic_hash` = HMAC-SHA256 of the digits with `ENCRYPTION_INDEX_KEY` for uniqueness and exact admin search; list shows the CNIC masked. CNIC photos, credentials, police certificates, appeal documents and child consent forms use `encrypted_storage` (file = `TFAENC1\n` + Fernet token), decrypted when served by `/private/`. Files saved before encryption are still served. `ENCRYPTION_KEYS` (newest first) allows rotation; `manage.py encrypt_private_data` encrypts old data and re-encrypts with the newest key. A key derived from `SECRET_KEY` is used when no keys are set (development) and stays usable for decryption; a system check fails outside development without keys. Intro videos and message media are not encrypted (size); they stay in private storage.
- TR-VER-10 ✅ Appeals (`Appeal`): a rejected or suspended teacher can appeal once per decision (`decision_at` = `reviewed_at` / `suspended_at`) within `APPEAL_WINDOW_DAYS` (30), with text and an optional document. Admin actions grant / deny; the reviewer who made the decision cannot decide; deny needs a note (shown to the teacher). Granting a suspension appeal lifts the suspension only when no safeguarding case about the teacher is open or referred; granting a rejection appeal sends the profile back to `submitted`.

### 3.4 Video review, payment and publishing
- TR-VID-1 ✅ New or replaced video → `video_status = pending`; removal → `none`.
- TR-VID-2 ✅ Approval (`approve_and_publish`) in one transaction: set approved, create `TeacherEarning(source=video)` (unique per lesson+source), queue publications.
- TR-VID-3 ✅ `VideoPublication` unique per (lesson, platform, source_file). Statuses: queued, uploading, published, failed, cancelled.
- TR-VID-4 ✅ Worker claims rows with a conditional `UPDATE … WHERE status=<old>` (safe with multiple workers), max 6 attempts, backoff 5·2ⁿ⁻¹ min, rows stuck in `uploading` > 8 h are reset.
- TR-VID-5 ✅ Before upload, cancel if the video was replaced, un-approved, or (social platforms) teacher consent withdrawn.
- TR-VID-6 ✅ Social platforms (`needs_mp4`) get an ffmpeg conversion: H.264, CRF 26, ≤ 1280 px wide, AAC 96 kbps, `+faststart`.
- TR-VID-7 ✅ Playback order for students: YouTube → Vimeo → Dailymotion → Internet Archive → own file. Facebook/Instagram/TikTok are never offered to students.
- TR-VID-9 ✅ Approval requires: teacher verified, teacher confirmed own content, reviewer copyright check (set by the approve action), and a guardian consent form (private file under `consents/<teacher_id>/`) when a child appears. `approve_and_publish` refuses otherwise.
- TR-VID-8 ⏳ Remove old platform copies when a video is replaced; delete local copy after backup and serve via signed URL.

### 3.5 External platform integrations

| Platform | API / protocol | Auth | Upload method | Notes |
|---|---|---|---|---|
| YouTube | Data API v3 `videos.insert` | OAuth2 refresh token (`youtube.upload`), obtained with `manage.py youtube_auth` | Resumable (POST metadata → PUT bytes) | category 27, `selfDeclaredMadeForKids`, privacy configurable; quota ≈ 6 uploads/day by default; unaudited projects forced private |
| Vimeo | API 3.4 `/me/videos` | Personal access token | tus, 16 MB chunks, resume at server offset | privacy configurable |
| Dailymotion | REST (private API key) | client_credentials | `/file/upload` → multipart → create video | channel `school`, `is_created_for_kids` |
| Internet Archive | IA-S3 | `LOW key:secret` | Single PUT | Non-ASCII metadata `uri()`-encoded; public and permanent |
| Facebook Page | Graph API `/{page}/videos` (graph-video host) | Long-lived Page token | `upload_phase` start / transfer / finish | Meta app review needed |
| Instagram | Graph API Reels container | Page / IG token | Resumable to `rupload.facebook.com`, poll `status_code`, `media_publish` | Business/Creator account; ≤ 15 min |
| TikTok | Content Posting API v2 direct post | OAuth2; access token 24 h; rotating refresh token stored in `PlatformToken` | `video/init` FILE_UPLOAD, chunks 5–64 MB with `Content-Range`, poll status | Unaudited apps post `SELF_ONLY` only |
| S3 backup | S3 API | Access key/secret | `upload_fileobj` (multipart) | Any S3-compatible store (R2, B2, S3, Wasabi, MinIO) |
| LiveKit | Twirp `RoomService.CreateRoom/DeleteRoom` | HS256 JWT signed with API secret | Room auto-egress to S3 | MP4 (video) / OGG (audio) recording; max 2 participants |

Requirements:
- TR-INT-1 ✅ A platform is enabled only when its credentials are configured.
- TR-INT-2 ✅ All HTTP calls have timeouts; any exception marks the attempt failed with the error stored (≤ 2,000 chars).
- TR-INT-3 ✅ Publishers receive an open file and size, never load whole videos into memory except one chunk.
- TR-INT-4 ⏳ Verify each integration against a sandbox/test account before launch (they are unit-tested against mocked responses only).

### 3.6 Messaging and calls
- TR-COM-1 ✅ Conversation unique per (teacher, student). `can_message` = teacher verified AND student role AND enrollment exists in any course of that teacher. Checked on create and on every send.
- TR-COM-2 ✅ Message kinds: text (≤ 4,000 chars), audio, video (kind from upload content type), call. Media extensions: webm, ogg, mp3, m4a, aac, wav, mp4, 3gp, mov; ≤ `MAX_MESSAGE_MEDIA_MB` (50).
- TR-COM-3 ✅ No delete endpoint for users. Media under `PRIVATE_MEDIA_ROOT/messages/<conversation_id>/<uuid>.<ext>`.
- TR-COM-4 ✅ Calls: room name `call-<conversation>-<random>`, created with auto-egress so recording starts with the room; `max_participants=2`, `empty_timeout=300`; call considered active for `CALL_MAX_MINUTES` (60) unless ended.
- TR-COM-5 ✅ Join tokens: identity = user id, grants `roomJoin/canPublish/canSubscribe` for one room, TTL = call max.
- TR-COM-6 ✅ Recording playback for staff with `messaging.view_call` via 15-minute presigned URL.
- TR-COM-7 ✅ Browser recorder: voice 32 kbps, video 640×360 at 350 kbps; message caps 5 min voice / 3 min video.
- TR-COM-9 ✅ `block_reason(teacher, student)` adds: guardian consent required when the student is under `GUARDIAN_CONSENT_UNDER_AGE` (18) or age unknown; consent can be withdrawn; `female_teachers_only` blocks non-female teachers. Calls also need `CALL_HOURS_START`–`CALL_HOURS_END` (8–20, Pakistan time). Checked on every send, call start and call join; join tokens expire at the call's maximum length or the end of call hours, and `manage.py end_calls` (every minute) ends calls that are over time or no longer allowed. Consent withdrawal ends the child's calls.
- TR-COM-11 ✅ Guardian consent counts only when `status = confirmed`, set by staff with a note and a method (phone call / in person), recording who and when. Changing guardian name, relation or phone, turning off female-only, or re-consenting after withdrawal resets it to pending; adding female-only does not. Guardian phone normalised to `03XXXXXXXXX`, refused if it matches a teacher's or staff phone; shared numbers highlighted. Optional SMS code (`SMS_BACKEND`): HMAC-hashed 6-digit code, 10-minute validity, 5 attempts, 60 s resend; required before staff can confirm when enabled.
- TR-COM-10 ✅ Every report opens a `SafeguardingCase` (review due in `SAFEGUARDING_REVIEW_HOURS` = 24). Call notices can be reported (against the other participant). A serious report on a teacher suspends them; every such case keeps the suspension, and a reviewer's manual suspension is never lifted by closing a case. Admin actions: uphold, not upheld (lifts suspension when no other suspending case is open), suspend; referral fields for police / FIA.
- TR-COM-12 ✅ Screening (`messaging/screening.py`): new text messages are normalised (NFKC, lower case, Urdu digits → 0–9) and matched against `ScreeningTerm` (whole word/phrase; staff edit in admin; defaults in English, Roman Urdu and Urdu) plus phone number, e-mail and @handle patterns. Categories saved in `Message.screening`. Admin filter "Needs review", actions "reviewed: no concern" and "open a safeguarding case". Never blocks a message.
- TR-COM-13 ✅ Retention: `manage.py purge_old_messages` (daily) deletes messages (and files) and ended calls (and their recording in the backup bucket) older than `MESSAGE_RETENTION_DAYS` (730). Conversations with any safeguarding case are kept. A call whose recording could not be deleted is kept and retried.
- TR-COM-14 ✅ Guardian present: `GuardianConsent.guardian_present_on_calls`. Calls record `guardian_required`; the child must tick "my guardian is with me" to start a call or before getting a join token (`guardian_confirmed_at`); the teacher sees a reminder to greet the guardian. Turning it off needs a new staff confirmation.
- TR-COM-8 ⏳ Real-time updates (polling or WebSocket) and notifications; call ringing.

### 3.7 Earnings
- TR-ERN-1 ✅ Reward on completion only if course free, ≥ `MIN_LESSONS_FOR_REWARD`, student ≠ teacher, none already exists.
- TR-ERN-2 ✅ Funds debited from the oldest fund with enough balance under `select_for_update`; otherwise earning `awaiting_funds`. Saving a fund in admin settles waiting earnings oldest-first.
- TR-ERN-3 ✅ Balance = Σ available earnings − Σ non-rejected payouts. Payout request locks the teacher row; must be ≥ `MIN_PAYOUT_PKR` and ≤ balance; teacher must be verified.
- TR-ERN-4 ✅ Unique constraints prevent double earnings: (enrollment, source) and (lesson, source).
- TR-ERN-5 ⏳ Double-entry ledger and reconciliation report before handling large sponsor volumes.
- TR-ERN-6 ⏳ Ad revenue: monthly job reads estimated revenue per video (YouTube Analytics API, `yt-analytics-monetary.readonly` scope; Dailymotion partner reports), matches it to `VideoPublication.external_id`, and creates `TeacherEarning(source=ads)` for the teacher share (`AD_REVENUE_TEACHER_SHARE`, default 0.7). One earning per (lesson, month); unique constraint prevents doubles.
- TR-ERN-7 ⏳ Refunds: reverse the sale earning (negative entry) and mark enrollment refunded; blocked if already paid out without balance.
- TR-ERN-8 ⏳ Tax: configurable withholding rate on payouts; annual statement per teacher (PDF/CSV).

## 4. Security and privacy requirements

| ID | Requirement | Status |
|---|---|---|
| SEC-1 | CSRF on all POST forms; state changes only via POST | ✅ |
| SEC-2 | Private files served only via `/private/<path>` after an owner/participant/permission check; `Cache-Control: private, no-store`; `nosniff`; path traversal blocked by storage | ✅ |
| SEC-3 | Upload extension and size validation; random stored file names | ✅ |
| SEC-4 | Secrets (API keys, tokens) only in environment variables; never in the repository | ✅ |
| SEC-5 | `DEBUG=0`, strong `SECRET_KEY`, HTTPS only, HSTS, secure cookies in production | ⏳ |
| SEC-6 | Login rate limiting and lockout | ⏳ |
| SEC-7 | Audit log of staff access to private files and recordings | ⏳ |
| SEC-8 | Field-level encryption for CNIC and encrypted identity documents (✅); bucket encryption for recordings (set on the bucket) | ✅ |
| SEC-9 | Data retention: delete messages/recordings after 2 years (`purge_old_messages`), reported conversations kept | ✅ |
| SEC-10 | Comply with Pakistan's data protection law (PECA 2016 and the Personal Data Protection Bill/Act as enacted) and platform terms (YouTube COPPA "made for kids", Meta/TikTok 13+) | ⏳ legal review |
| SEC-11 | Children never directed to 13+ platforms; social publishing only with teacher consent | ✅ |
| SEC-12 | Two-factor login (TOTP) required for every staff account (and any user with permissions); key issued on the server only; per-account lockout | ✅ |
| SEC-13 | No ad networks, ad trackers or third-party analytics scripts on any page; analytics self-hosted | ✅ |
| SEC-14 | External security test (penetration test) before public launch | ⏳ |
| SEC-15 | Messaging and calls check guardian consent, call hours and the female-teachers-only setting on the server, not only in the UI | ✅ |
| SEC-16 | Safeguarding suspension immediately blocks the teacher's messaging, calls, publishing and payouts | ✅ |

## 5. Performance and capacity

| Requirement | Target |
|---|---|
| HTML page size (no media) | < 100 KB; CSS ~4 KB; no JS framework |
| Time to first byte | < 500 ms at p95 for course and lesson pages |
| Concurrent users at launch | 500 concurrent, 50 req/s on one 2 vCPU / 4 GB server with PostgreSQL |
| Video upload | Up to 300 MB; nginx `client_max_body_size 320m`; upload timeout ≥ 30 min |
| Recording bitrate | 350 kbps video ⇒ ~26 MB per 10 minutes |
| Call bandwidth | ~400 kbps per participant at 360p; audio calls ~32 kbps |

## 6. Internationalisation

- ✅ `LANGUAGE_CODE = ur`; `LANGUAGES = ur, en`; `LocaleMiddleware`; `dir="rtl"` from `get_current_language_bidi`.
- ✅ All UI strings wrapped in `{% trans %}` / `gettext`; Urdu catalogue in `locale/ur` (compiled `.mo` committed).
- ⏳ Add `sd`, `ps`, `pa` interface catalogues (Django needs custom `LANG_INFO` for some codes).

## 7. Configuration

All settings are environment variables (see `config/settings.py` and README). Groups: core (`SECRET_KEY`, `DEBUG`,
`ALLOWED_HOSTS`, `SITE_URL`), economics (`COMPLETION_REWARD_PKR`, `VIDEO_LESSON_REWARD_PKR`, `MIN_LESSONS_FOR_REWARD`,
`TEACHER_SALE_SHARE`, `MIN_PAYOUT_PKR`, `PAYMENT_ACCOUNT_INFO`), limits (`MAX_VIDEO_UPLOAD_MB`, `MAX_DOCUMENT_UPLOAD_MB`,
`MAX_MESSAGE_MEDIA_MB`, `CALL_MAX_MINUTES`), storage (`PRIVATE_MEDIA_ROOT`, `BACKUP_S3_*`), platforms (`YOUTUBE_*`,
`VIMEO_*`, `DAILYMOTION_*`, `ARCHIVE_ORG_*`, `FACEBOOK_*`, `INSTAGRAM_*`, `TIKTOK_*`), calls (`LIVEKIT_*`,
`CALL_RECORDING_PREFIX`).

## 8. Deployment and operations requirements

| ID | Requirement | Status |
|---|---|---|
| OPS-1 | Gunicorn behind nginx (TLS), static files collected, media via nginx or CDN | ⏳ |
| OPS-2 | Private files: nginx `internal` location + `X-Accel-Redirect` from the Django view (enables range requests for Safari video) | ⏳ |
| OPS-3 | `ffmpeg` installed on app and worker hosts | ⏳ |
| OPS-4 | Worker: systemd service `publish_videos --loop` or cron every 5 min; cron `end_calls` every minute | ⏳ |
| OPS-5 | Daily PostgreSQL backups to a different region; restore tested monthly | ⏳ |
| OPS-6 | Error tracking (e.g. Sentry) and uptime checks; alert on failed publications > 0 for 24 h | ⏳ |
| OPS-7 | LiveKit server with TURN (TCP/443) for restrictive mobile networks | ⏳ |
| OPS-8 | Migrations run on deploy; zero-downtime for additive changes | ⏳ |
| OPS-9 | Staging environment with test platform accounts; every release deployed there first (`ENVIRONMENT=staging` banner + noindex ✅; server ⏳) | ⏳ |
| OPS-10 | Monthly job: ad-revenue import (TR-ERN-6) and sponsor fund reconciliation report (TR-ERN-5) | ⏳ |

## 9. Testing requirements

- ✅ Django test suite (65 tests): access rules, rewards/funding, payouts, onboarding (with a real ffmpeg duration check), private file permissions, messaging rules, LiveKit token/room payloads, every platform publisher against mocked HTTP, MP4 conversion, consent gating.
- ✅ Browser checks with Playwright and fake camera/mic for recording, upload, messaging and Urdu RTL layout.
- ⏳ CI (GitHub Actions) running tests on every push, with ffmpeg installed.
- ⏳ Integration tests against platform sandboxes/test accounts; LiveKit end-to-end call test.
- ⏳ Load test (Locust) at 2× launch target.
- ⏳ Accessibility and low-bandwidth tests (Chrome throttling "Slow 3G").

## 10. Acceptance criteria for launch

1. All P0 PRD requirements ✅ (including safeguarding items VER-8, COM-8, COM-10, COM-11) and SEC-5/6/7/12/14/15/16, OPS-1–6, OPS-9 done.
2. PostgreSQL and object storage in production; backups verified.
3. YouTube API audit passed and quota increased; LiveKit tested from Jazz, Zong, Telenor and Ufone mobile networks.
4. Safety review process staffed (verification ≤ 5 days, reports ≤ 48 h).
5. Legal review of privacy policy, recording consent and data retention completed.
