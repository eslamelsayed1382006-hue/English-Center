Englishot Blue Academy — local functional MVP
Mr. Mohamed Mousa

1. Install Python 3.10 or newer (no extra packages needed).
2. Extract this ZIP. Open a terminal in the extracted folder.
3. Run: python server.py (on Windows, py server.py also works).
4. On first run, enter a teacher password (10+ characters). The teacher username is teacher.
5. Visit http://127.0.0.1:8000 in Chrome. Students can register separate accounts.

The teacher can create courses, publish text homework and multiple-choice exams, review submissions, and grade homework. Students can enroll, submit answers, and see grades. Exams are scored on the server. Data persists in academy.sqlite3; keep a backup of that file. Interactive classroom lessons are preserved in classroom.html. Their existing audio, handwriting recognition and local lesson progress are separate from the server-based submission records.

Exam question format (one line per question):
Which is a vowel? | B | A | T | M | 2

This is a local prototype, not a publicly deployed production service. Before internet deployment, add HTTPS/secure cookies, brute-force protection, administrator account recovery, database backup, privacy/consent procedures for children, and a production web server. Do not expose the built-in server directly to the internet. The old standalone classroom has local drawing tools; it is not a live shared classroom, and its student-side interface is not a security boundary. No payment, video calls, or cross-device lesson mastery synchronization implemented. Some classroom sound and handwriting resources require internet.


PRO UPDATE
Home: learning progress and last lesson on this device, day/night theme. Teacher: roster, pending grades, quick actions. Student: assigned/submitted counts and graded-points percentage. Audio: choose recorded words or device voice, and choose online or installed offline pack. Extract the downloaded audio/images folders alongside classroom.html to use them on the local server. External recordings and actual handwriting accuracy are not verified; internet may be required. Theme and voice preferences are local browser settings. The server is still a local MVP, not production-ready.

Glass Studio: redesigned interactive classroom at /classroom.html. Five themes retained. Roadmap is planned, not implemented.

School pathways: Foundation + Preparatory 1–3 + Secondary 1–2. Grade units and text edits are local browser storage, not synchronized with server accounts; no official grade curriculum is preloaded.

VIDEO STUDIO / مكتبة الفيديوهات
1. Run server.py (Python 3.10+) and sign in as teacher. In Dashboard choose Manage videos, or open the library from the homepage or a grade page.
2. Choose a local MP4/WebM/MOV/Ogg file (up to 1 GiB), title, grade, term and optional unit. Save as draft or publish. MP4 H.264/AAC is recommended; browser codec support varies. No transcoding is included.
3. Video files are stored in video_media beside the SQLite database by default. Back up both together. ENGLISHOT_MEDIA_DIR can override the media location. All signed-in students can watch published videos; grade labels are filters, not enrollment permissions. Only teacher can upload/edit/delete. Video streaming supports byte ranges. No DRM; files may be copied by authorized viewers.
4. Standalone HTML uses IndexedDB on the current browser only, when permitted. It does not sync with server or other devices. Storage limits vary. Keep originals.
5. Development server only; do not expose publicly without HTTPS, production hosting, upload quotas/rate limits, media scanning and security review. This project does not include hosting or video CDN. School unit text editor remains local; it is not a shared curriculum database.

ADMIN STUDIO UPDATE: Read README_AR.txt for the current setup, migration and role instructions. First teacher account is now Owner. Server-based units, documents, parent links and roles are implemented. PDF viewer requires PyMuPDF (requirements.txt). The prior README describes older versions; where it differs, the new instructions take precedence.

EMAIL OTP UPDATE: use Setup_Gmail.bat, then register at /register. The six-digit code is valid for 10 minutes, with five attempts and a 60-second resend cooldown. Read README_AR.txt.
