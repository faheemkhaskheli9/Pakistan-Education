# Product Requirements Document (PRD)

**Product:** Taleem For All (تعلیم سب کے لیے)
**Version:** 1.0 · **Date:** November 2026 · **Status:** MVP built, pre-launch
**Related:** [TRD](TRD.md) · [System Design](SYSTEM_DESIGN.md) · [Revenue Model](REVENUE_MODEL.md) · [Roadmap](ROADMAP.md)

---

## 1. Summary

Taleem For All is a low-cost online learning platform for out-of-school and under-served children in Pakistan,
in rural and urban areas. Verified local teachers teach in the children's own languages. Learning is free or very
cheap for children. Teachers earn from sponsor-funded rewards, paid video lessons and optional low-priced courses.

## 2. Problem

- Pakistan has one of the largest out-of-school child populations in the world (over 25 million children aged
  5–16), concentrated in rural Sindh, Balochistan, Khyber Pakhtunkhwa and South Punjab.
- Barriers: distance to school, cost, child labour, and teaching in a language the child does not speak at home.
- Existing online learning is mostly in English or Urdu, needs good internet, and is built for school-going urban children.
- Many educated young people in the same communities could teach but have no way to earn from it.

## 3. Goals and non-goals

### Goals
| # | Goal | Measure |
|---|---|---|
| G1 | Children learn foundational literacy and numeracy in their own language | Course completions; baseline vs. end-of-course assessment scores |
| G2 | Free for children | ≥ 90% of enrollments are in free courses |
| G3 | Teachers earn a fair income | Median monthly teacher earnings; payout success rate |
| G4 | Works on cheap Android phones and slow networks | Page weight < 100 KB without media; usable on 2G/3G |
| G5 | Children are safe | 100% of teachers verified before contact; all communication recorded; report response < 48 h |
| G6 | Sponsors trust where money goes | Every rupee traceable to a completion or approved video |

### Non-goals (for v1)
- Replacing formal schooling or issuing government-recognised certificates.
- Native mobile apps (the website is an installable PWA instead).
- Automated content moderation (all review is manual in v1).
- Live classes with many students (calls are 1 teacher : 1 student).

## 4. Users (personas)

| Persona | Description | Needs |
|---|---|---|
| **Out-of-school child (6–14)**, rural | Shared family phone, intermittent 3G, may not read yet, speaks Sindhi/Pashto/Saraiki/Balochi at home | Audio-first lessons in home language, free, works offline, simple UI |
| **Urban learner** | Own or parent's phone, better internet, may pay small fees | Exam help, English, digital skills |
| **Parent / guardian** | Often low literacy | Trust that the child is safe; zero or low cost |
| **Teacher** | Matric to Master's educated, local, often unemployed or underpaid | Easy course creation from a phone, steady income, fair review |
| **Sponsor** | Diaspora, NGO, CSR, government programme, zakat donor | Transparent impact, low overhead |
| **Reviewer / admin** | Platform staff or partner NGO | Efficient queues: teacher verification, video review, reported messages, payouts |

## 5. User journeys

1. **Child learns:** opens site → picks language and "Free only" → joins course → listens/reads/watches lesson →
   taps "I finished this lesson" → completes course → teacher is rewarded.
2. **Teacher onboards:** signs up as teacher → submits CNIC, credentials, 5–10 min intro video → reviewer approves →
   can publish courses, contact students, request payouts.
3. **Teacher creates content:** creates course → adds lessons (text, voice recording, YouTube link, recorded or
   uploaded video) → recorded video goes to review → approval pays the teacher and publishes the video to YouTube and other platforms.
4. **Student asks for help:** "Ask the teacher" → text, voice or video message, or recorded audio/video call.
5. **Sponsor funds:** admin records a sponsor fund → waiting teacher rewards are paid automatically.
6. **Teacher gets paid:** requests payout to JazzCash/Easypaisa/bank → admin pays and marks paid.

## 6. Functional requirements

Priority: **P0** = launch blocker, **P1** = launch, **P2** = after launch. Status: ✅ built, ⏳ planned.

### 6.1 Accounts
| ID | Requirement | P | Status |
|---|---|---|---|
| ACC-1 | Sign up with username + password; phone optional (many children have no email) | P0 | ✅ |
| ACC-2 | Roles: student, teacher, sponsor, staff | P0 | ✅ |
| ACC-3 | Store district and preferred language | P1 | ✅ |
| ACC-4 | Interface in Urdu (RTL) and English; language switcher on every page | P0 | ✅ |
| ACC-5 | Interface in Sindhi, Pashto, Punjabi | P1 | ⏳ |
| ACC-6 | Guardian account managing several children on one phone | P1 | ⏳ |
| ACC-7 | Phone OTP verification | P1 | ⏳ |

### 6.2 Learning
| ID | Requirement | P | Status |
|---|---|---|---|
| LRN-1 | Browse and filter courses by language (11), subject, level, free only | P0 | ✅ |
| LRN-2 | Join free courses instantly; paid courses after payment confirmation | P0 | ✅ |
| LRN-3 | Lessons with text, audio recording, embedded YouTube, approved teacher video | P0 | ✅ |
| LRN-4 | Fallback links when the main video player fails (Vimeo, Dailymotion, Internet Archive, this site) | P1 | ✅ |
| LRN-5 | Progress bar; course completion when all lessons are done | P0 | ✅ |
| LRN-6 | Pages already opened work offline | P1 | ✅ |
| LRN-7 | Quizzes (picture/audio based); completion requires passing | P1 | ✅ |
| LRN-8 | Download a whole course for offline use | P2 | ⏳ |
| LRN-9 | Baseline test taken before the first lesson; the same test repeated at course end to measure learning gain (per-course test written by the teacher; standard reading/maths placement test ⏳) | P1 | ✅ |
| LRN-10 | Student rating and short feedback per course (stars; comment private to teacher and staff). Guardian ratings and voice/emoji feedback ⏳ | P1 | ✅ |
| LRN-11 | Accessibility: captions on videos, voice-guided navigation, icon-only mode, content for children with disabilities | P2 | ⏳ |
| LRN-12 | Learning record that maps to provincial non-formal education / accelerated learning programmes, to help children re-enter school | P2 | ⏳ |
| LRN-13 | Offline distribution of courses by SD card / Bluetooth for children without internet or smartphones | P2 | ⏳ |

### 6.3 Teaching
| ID | Requirement | P | Status |
|---|---|---|---|
| TCH-1 | Create/edit courses and lessons from a phone | P0 | ✅ |
| TCH-2 | Record lecture in the browser (camera, or screen + mic on desktop) or upload video | P0 | ✅ |
| TCH-3 | Paste YouTube links (watch, youtu.be, shorts) which are embedded | P0 | ✅ |
| TCH-4 | See students per course, progress and completions | P1 | ✅ |
| TCH-5 | See video review status and per-platform publishing status | P1 | ✅ |
| TCH-6 | Course content reviewed by staff before first publishing; later changes flagged for spot checks | P0 | ✅ |
| TCH-7 | See learning gain (before/after test) and average rating per course | P1 | ✅ |

### 6.4 Teacher verification
| ID | Requirement | P | Status |
|---|---|---|---|
| VER-1 | Collect legal name, CNIC number (13 digits, unique), CNIC front/back photos | P0 | ✅ |
| VER-12 | CNIC number and identity documents encrypted at rest | P1 | ✅ |
| VER-2 | Collect all educational credentials with document scans | P0 | ✅ |
| VER-3 | Collect a 5–10 minute introduction video (recorded or uploaded); length checked on the server | P0 | ✅ |
| VER-4 | Submit only when complete; locked while under review; reviewer note on rejection | P0 | ✅ |
| VER-5 | Unverified teachers cannot publish, request payouts or contact students | P0 | ✅ |
| VER-6 | Identity documents visible only to the teacher and authorised reviewers | P0 | ✅ |
| VER-7 | NADRA / third-party CNIC verification | P2 | ⏳ |
| VER-8 | Police character certificate uploaded and checked before approval; renewed every 2 years | P0 | ✅ |
| VER-9 | Appeal of rejection or suspension (once per decision, within 30 days), decided by a different reviewer | P1 | ✅ |
| VER-10 | Teacher gender recorded (for the female-teachers-only option) | P0 | ✅ |
| VER-11 | Teachers with repeated low ratings or upheld reports are re-reviewed (admin filter "needs re-review") | P2 | ✅ |

### 6.5 Video review and publishing
| ID | Requirement | P | Status |
|---|---|---|---|
| VID-1 | Uploaded/recorded lesson videos hidden from students until manually approved | P0 | ✅ |
| VID-2 | Approval pays a fixed fee to the teacher, once per lesson | P0 | ✅ |
| VID-3 | After approval, publish automatically to YouTube (main player) | P0 | ✅ |
| VID-4 | Also publish to Vimeo, Dailymotion, Internet Archive | P1 | ✅ |
| VID-5 | Also publish to Facebook Page, Instagram Reels, TikTok — only with teacher consent; never linked to children | P1 | ✅ |
| VID-6 | Private backup outside YouTube (S3-compatible storage) | P0 | ✅ |
| VID-7 | Failed uploads retry automatically; admin can retry or cancel | P0 | ✅ |
| VID-8 | Replaced video needs new review; no double payment | P0 | ✅ |
| VID-9 | Short vertical clips for Reels/TikTok/Shorts | P2 | ⏳ |
| VID-10 | Review checklist includes copyright: no copied textbooks, music or other creators' videos (avoids strikes on platform channels) | P0 | ✅ |
| VID-11 | Guardian consent form on file for any child who appears or is heard in a published video | P0 | ✅ |

### 6.6 Communication (recorded for review)
| ID | Requirement | P | Status |
|---|---|---|---|
| COM-1 | Text, voice and video messages between a verified teacher and their enrolled students only | P0 | ✅ |
| COM-2 | One-to-one audio and video calls | P1 | ✅ |
| COM-3 | Everything stored; users cannot delete; calls recorded from the first second | P0 | ✅ |
| COM-4 | Visible notice that messages and calls are recorded | P0 | ✅ |
| COM-5 | Either side can report a message; reviewers see flagged queue | P0 | ✅ |
| COM-6 | Guardian can view their child's conversations | P1 | ⏳ |
| COM-7 | Notifications (push/SMS) for new messages and calls | P1 | ⏳ |
| COM-8 | Guardian consent before a child under the set age can message or call a teacher, confirmed by staff with the guardian (phone call or in person; optional SMS code) | P0 | ✅ |
| COM-9 | Calls only in set hours (e.g. 8 am–8 pm), with a maximum length; guardian can require being present (the child confirms before each call) | P1 | ✅ |
| COM-10 | Girls' guardians can choose "female teachers only" for messaging and calls | P0 | ✅ |
| COM-11 | Safeguarding escalation: serious report → teacher suspended at once, reviewed within 24 h, referred to police / FIA cybercrime when required | P0 | ✅ |
| COM-12 | Automatic screening of message text (contact details, meeting, photos, money, secrecy; English, Roman Urdu, Urdu) puts messages first in the review queue; never blocks | P1 | ✅ |
| COM-13 | Messages and call recordings deleted after 2 years, except conversations with a report | P1 | ✅ |
| COM-14 | Speech-to-text screening of voice messages and call recordings | P2 | ⏳ |

### 6.7 Earnings and payments
| ID | Requirement | P | Status |
|---|---|---|---|
| ERN-1 | Sponsor funds recorded by admin; balance tracked | P0 | ✅ |
| ERN-2 | Completion reward (default 150 PKR) per student who completes a free course with ≥ 3 lessons | P0 | ✅ |
| ERN-3 | Rewards wait when funds are empty and settle automatically when funds arrive | P0 | ✅ |
| ERN-4 | Paid courses: teacher receives 80% of price after payment is confirmed | P1 | ✅ |
| ERN-5 | Approved video fee (default 300 PKR) | P0 | ✅ |
| ERN-6 | Payout requests to JazzCash / Easypaisa / bank; minimum 500 PKR; cannot exceed balance | P0 | ✅ |
| ERN-7 | Online payment and automatic payouts via JazzCash/Easypaisa APIs | P2 | ⏳ |
| ERN-8 | Public sponsor page and donation receipts | P2 | ⏳ |
| ERN-9 | Monthly ad-revenue pool from YouTube/Dailymotion shared among teachers by views (default 70% teachers / 30% platform) | P2 | ⏳ |
| ERN-10 | Refunds for paid courses (within 7 days, if under 25% of lessons done); teacher earning reversed | P1 | ⏳ |
| ERN-11 | Income tax withholding on teacher payouts where required, and annual earnings statements | P1 | ⏳ |
| ERN-12 | Monthly reconciliation of sponsor funds vs. earnings and payouts; annual external audit | P1 | ⏳ |

### 6.8 Administration and review
| ID | Requirement | P | Status |
|---|---|---|---|
| ADM-1 | Queues: teacher verification, video review, video publications, reported messages, payouts, payments | P0 | ✅ |
| ADM-2 | Play messages and call recordings inside the admin | P0 | ✅ |
| ADM-3 | Fine-grained reviewer permissions (verification vs. safety vs. finance) | P1 | ✅ (Django permissions) |
| ADM-4 | Impact dashboard for sponsors | P2 | ⏳ |
| ADM-5 | Two-factor login for all staff (they can see CNICs and recordings) | P0 | ✅ |
| ADM-6 | Usage analytics (privacy-friendly, no ad trackers) to measure the success metrics in section 8 | P1 | ⏳ |
| ADM-7 | Support for teachers and guardians by helpline and WhatsApp, in local languages | P1 | ⏳ |

### 6.9 Operations, legal and outreach (not software)
| ID | Requirement | P | Status |
|---|---|---|---|
| ORG-1 | Safeguarding policy: code of conduct for teachers, reporting steps, staff trained to handle reports (policy page drafted; staff training ⏳) | P0 | ⏳ |
| ORG-2 | Terms of service, privacy policy, teacher contract, recording consent, child image/voice consent form (Urdu and English) (drafts in the app; lawyer review ⏳) | P0 | ⏳ |
| ORG-3 | Reviewer staffing plan: reviewers needed for teachers, videos, reports and payouts, with time targets | P0 | ⏳ |
| ORG-4 | Outreach through field partners (NGOs, mosques, community centres, lady health workers) to find out-of-school children | P1 | ⏳ |
| ORG-5 | Shared-device model: one family or centre phone used by several children | P1 | ⏳ |
| ORG-6 | Teacher training: short course on teaching young children, safeguarding and recording good videos | P1 | ⏳ |
| ORG-7 | Budget, team plan and dated timeline for pilot and launch; pilot districts chosen | P0 | ⏳ |

## 7. Non-functional requirements

| Area | Requirement |
|---|---|
| Connectivity | Usable on 2G/3G; HTML pages without media < 100 KB; recordings at 350 kbps video / 32 kbps voice |
| Devices | Android phones with Chrome from ~2019 onward; desktop browsers |
| Languages | Content in 11 languages; RTL interface |
| Accessibility | Audio for pre-readers; large tap targets; works without JavaScript except recording and calls; captions and voice navigation (planned) |
| Safety | Verified teachers only; all communication recorded and reviewable; no child linked to 13+ social apps; no ads or ad trackers on student pages |
| Privacy | CNIC, documents, messages stored privately; access logged and limited to authorised staff (logging ⏳) |
| Reliability | External platform failures never block learning; uploads retry; lesson pages have fallbacks |
| Cost | Runs on one small server at launch; media on low-cost object storage |

## 8. Success metrics (first 12 months)

| Metric | Target |
|---|---|
| Registered children | 50,000 |
| Monthly active learners | 15,000 |
| Course completions | 20,000 |
| Children improving ≥ 1 level on baseline test | 60% of completers |
| Verified teachers | 1,000 |
| Teachers earning ≥ 5,000 PKR/month | 200 |
| Sponsor funds raised | 30 million PKR |
| Median teacher verification time | < 5 days |
| Reported message first review | < 48 hours |
| Safety incidents involving verified teachers | 0 unresolved |

## 9. Monetisation

See [REVENUE_MODEL.md](REVENUE_MODEL.md). Summary: sponsor funds pay completion rewards and video fees; low-price
courses (80/20 split) fund the platform; planned live classes, learning centres, adult certificates and government/NGO contracts.
Advertising: YouTube (and a little Dailymotion) ad revenue on published lessons, shared with teachers by views.
Ad income will be small (children's videos get only non-personalised ads, and rates in Pakistan are low), and
there are no ads on the platform's own pages for children.

## 10. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Fake students to farm completion rewards | Sponsor money lost | Min lessons per course, one reward per enrollment, admin-approved payouts; quizzes + guardian OTP (planned) |
| Child safety incident | Severe | Verification, recorded communication, reporting, enrolled-only contact, guardian visibility (planned) |
| Sensitive data leak (CNIC, recordings) | Legal, trust | Private storage, permission checks, CNIC and identity documents encrypted at rest, 2-year retention of messages and recordings |
| YouTube blocked or slow in Pakistan | Lessons unwatchable | Fallback players and own copy |
| Platform API approval delays (YouTube audit, Meta/TikTok review) | Social reach delayed | Platforms optional; core learning unaffected |
| Low sponsor funding | Teachers leave | Rewards wait for funds; paid courses; institutional partners |
| Low literacy users | Drop-off | Audio-first lessons, simple UI, local language |
| Parents don't let girls learn online | Girls excluded | Female-teachers-only option, guardian visibility, recorded communication, female field staff |
| Copyright strike on platform channels | Channel suspended, videos lost | Copyright check in review; own backup copies |
| Abuse by a verified teacher | Severe | Police certificate, immediate suspension, escalation to authorities, call hours and guardian presence |
| Ad revenue lower than expected | Little extra teacher income | Treated as a bonus only; sponsors and courses remain the main income |
| Children can't be reached (no phone, not aware) | Low impact | Field partners, shared devices, offline SD card distribution |

## 11. Release plan

| Phase | Scope |
|---|---|
| **Pilot** (2 districts, ~20 teachers, ~1,000 children) | Current MVP, manual payments, one NGO sponsor; before start: police certificates, guardian consent, female-teachers-only option, staff 2FA, safeguarding policy and legal documents |
| **Launch** | Quizzes, baseline test, guardian accounts, notifications, Sindhi/Pashto UI, ratings, refunds, tax handling, PostgreSQL + object storage |
| **Scale** | Online payments, sponsor dashboard, ad-revenue sharing, Android app wrapper, IVR/SMS lessons, offline SD card distribution |

## 12. Open questions

1. Legal entity and sponsor money handling (trust/NGO vs. company), and zakat eligibility.
2. Data retention period for messages and call recordings (built with 2 years; confirm in legal review).
3. Should guardians consent before a child can message or call a teacher?
4. Minimum age for students to use messaging without a guardian?
5. Partnering with provincial education departments for curriculum alignment and recognition.
6. Teacher share of ad revenue (proposal 70%) and whether it is paid monthly or with payouts.
7. Are the platform's Facebook Page and TikTok account eligible for monetisation from Pakistan? (Check each programme's current country list.)
8. Tax treatment of teacher payouts (are teachers contractors? is withholding required?).
9. Pilot budget, team size and number of reviewers; which two pilot districts.
10. Minimum age and process for guardian consent (OTP to guardian phone? field staff visit?).
