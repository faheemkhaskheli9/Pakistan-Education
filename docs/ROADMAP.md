# Roadmap

## Phase 1 — MVP (this repository)
- [x] Student and teacher accounts
- [x] Courses and lessons in 11 local languages, Urdu RTL interface
- [x] Audio lessons for pre-readers, offline cache of opened pages
- [x] Sponsor fund, completion rewards, paid courses, payout requests
- [x] YouTube embeds, in-browser lecture recording, video uploads paid after review
- [x] Teacher verification: CNIC, credentials, 5–10 minute intro video, manual approval
- [x] Teacher–student text, voice and video messages and recorded audio/video calls, with reporting
- [x] Reviewed videos published to YouTube, Vimeo, Dailymotion and Internet Archive, with private S3 backup
- [x] Facebook Page, Instagram Reels and TikTok publishing (teacher consent, MP4 conversion)

## Before pilot — Safeguarding and planning
- [x] Police character certificate for every teacher (renewed every 2 years)
- [x] Guardian consent before a child can message or call a teacher, confirmed by staff call or in person
- [ ] Choose an SMS provider and enable the guardian SMS code (`SMS_BACKEND`)
- [x] "Female teachers only" option for girls; teacher gender recorded
- [x] Safeguarding policy and escalation (immediate suspension, referral to police / FIA cybercrime)
- [x] Copyright check and child image/voice consent in video review
- [x] Two-factor login for staff; staging mode (`ENVIRONMENT=staging`)
- [ ] Staging server with test platform accounts
- [x] Terms of service, privacy policy, teacher agreement, child safety policy, child consent form (Urdu and English drafts)
- [ ] Lawyer review of the legal texts; staff safeguarding training
- [ ] Budget, team and reviewer staffing plan, dated timeline, pilot districts chosen

## Phase 2 — Learning quality and safety
- [x] Encrypt CNIC numbers and identity documents at rest
- [ ] NADRA / third-party CNIC verification
- [x] Data retention for messages and recordings (2 years, reported conversations kept), and a privacy policy
- [x] Automatic keyword screening of messages to prioritise reviews
- [ ] Speech-to-text screening of voice messages and call recordings
- [ ] Guardian visibility of their child's conversations
- [ ] Push/SMS notification for new messages and incoming calls
- [x] Quizzes per lesson (picture and audio based for young children); completion requires passing
- [x] Course review/approval before publishing (content safety)
- [ ] Guardian accounts managing several children on one phone
- [ ] Sindhi, Pashto and Punjabi interface translations
- [ ] Download a whole course for offline use
- [x] Baseline test and end-of-course test to measure learning gain (per course)
- [x] Course ratings and feedback from students; re-review of low-rated teachers
- [ ] Guardian ratings and voice/emoji feedback for non-readers (needs guardian accounts)
- [x] Option to require a guardian present on calls (call hours and maximum length done)
- [x] Appeals for rejected or suspended teachers
- [ ] Refunds for paid courses; tax withholding and annual teacher statements
- [ ] Privacy-friendly analytics for the success metrics; helpline / WhatsApp support
- [ ] Security test before public launch

## Phase 3 — Reach
- [ ] Android app (wrap the PWA) with low data mode
- [ ] SMS / WhatsApp lesson reminders; IVR (call-in) audio lessons for basic phones; automated IVR guardian consent call
- [ ] Community learning center mode (one teacher device, many children)
- [ ] Online JazzCash / Easypaisa payment and automatic payouts
- [ ] Public sponsor page and donation receipts
- [ ] Outreach through field partners (NGOs, mosques, community centres); shared-device model
- [ ] Offline course distribution by SD card / Bluetooth
- [ ] Teacher training course (teaching young children, safeguarding, recording videos)

## Phase 4 — Scale
- [ ] PostgreSQL, object storage/CDN for media (required before hosting many videos)
- [ ] Delete local video copies once backed up, serve fallback from backup via signed links
- [ ] Remove old platform copies when a teacher replaces a video
- [ ] Video compression/transcoding to small mp4 (ffmpeg worker) and resumable uploads for slow networks
- [ ] Reviewer role and checklist, per-minute video pay rates
- [ ] Short vertical clips (1 minute) cut from lectures for Reels/TikTok/YouTube Shorts
- [ ] Impact dashboard for sponsors (children reached, completions by district)
- [ ] Alignment with the Single National Curriculum and provincial textbooks
- [ ] Learning records that map to provincial non-formal education programmes (path back to school)
- [ ] Ad-revenue sharing: monthly YouTube/Dailymotion revenue import, 70% shared with teachers by views
- [ ] Accessibility: captions, voice navigation, content for children with disabilities
- [ ] Monthly sponsor fund reconciliation and annual external audit
