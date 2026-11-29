# Film Room — audit, risks and roadmap

Status: Phase 4 is commit `c8cc582`. Live body tracking is commit `bc4935b`. Martial arts tabs,
Wrestling, the history loader fix and the sport count API are the commit that follows it (see
`git log`). The baseline at each point is in "Test baseline history" below.

Legend: **Implemented** = built and tested here. **Experimental** = built, not validated on real people.
**Planned** = not started.

## 1. Assessment

Film Room is a working single-operator tool. It analyses uploaded footage or sampled live frames with
Claude, returns structured, frame-referenced coaching notes, stores video privately for seven days,
keeps a history, and gives a training dashboard built from saved reports. It is a credible prototype
for one athlete. It is not yet a product for many athletes.

## 2. Working features (verified)

| Area | Status | Evidence |
|---|---|---|
| Access control (one operator access code, hashed sessions, login throttle, CSRF header) | Implemented | `tests/test_auth.py`, `tests/test_security.py` |
| Upload validation (container, codec, size, duration, dimensions) and 7-day private video retention | Implemented | `tests/test_videos.py`, retention tests in `tests/test_security.py` |
| Film review: structured report, frame references, overclaim filter, athlete attribution | Implemented | `tests/test_reports.py`, `tests/test_athlete*.py` |
| Five sport definitions (Boxing, Kickboxing, Muay Thai, MMA, BJJ) with prompts and areas | Implemented; coaching text not yet validated by a coach | `app/disciplines.py`, `tests/test_disciplines.py` |
| Report cache (identical request is not re-billed or duplicated) | Implemented | `tests/test_server.py` |
| Report deletion (single and all, with confirmation) and cascade | Implemented | `tests/test_report_deletion.py`, `tests/test_review_fixes.py` |
| Training analytics: dashboard, recurring issues, comparison, drill library, practice log, history | Implemented; rules documented in README | `tests/test_analytics.py`, `tests/test_dashboard.py`, `tests/test_training_views.py` |
| Database migrations 1–5, verified upgrade of the real database | Implemented | `tests/test_migrations.py`, Phase 4 verification |
| Live AI cues during a camera session (Claude, every 8 s, up to 60 cues) | Implemented; sends frames to an external API | `tests/test_live_api.py` (opt-in), UI disclosure |
| Live body tracking for squats and push-ups (on-device pose, rep count, form notes) | Experimental; camera path not exercised on a real person | `tests/browser/tracking_checks.js` (11 synthetic checks), `tests/test_frontend_contract.py` |

## 3. Missing or incomplete against the brief

- **Wrestling** is not a sport. The brief requires six tabs; there are five.
- **Martial arts tabs** do not exist. Sports appear only as a dropdown.
- **Athlete profiles**: no table, no identity model. Stance, experience and goals are not stored.
- **Per-sport terminology, combination libraries, training modes, metrics**: not implemented. Only the
  technique areas and prompt text exist per sport.
- **Motion-aware sampling, event detection, segmentation**: not implemented. Frames are sampled at a
  fixed interval, which the brief rightly calls insufficient for fast movement.
- **Live calibration** (lighting, visibility, camera angle checks): not implemented.
- **Movement recognition** (strikes, defence, movement, orthodox and southpaw): not implemented.
- **Voice coaching, combination callouts, round timers, rest timers**: not implemented.
- **Adaptive training, training plans, AI coach chat**: not implemented.
- **Validation process** (labelled clips, precision and recall, coach review of feedback): not implemented.
- **Frontend navigation** matches none of the brief's main navigation items.

## 4. Architectural weaknesses and technical risks

Ranked by impact on the product, not by effort.

1. **Single-operator auth is the main blocker for a commercial product.** There is one access code and no
   user accounts. Every record belongs to "owner". Multi-user needs accounts, per-user data isolation on
   every query, password or identity-provider login, and account recovery. This is a rewrite of
   `auth.py` and every query, so it should be decided before more features depend on the single-owner model.
2. **Live cues send frames to an external API continuously.** `/api/live-cue` sends three frames every
   eight seconds during a camera session, up to 60 requests. The brief says continuous live video must
   not go to external AI unless necessary and disclosed. It is disclosed, but the default should move
   toward on-device tracking (already started) and external calls only for reviewed clips.
3. **Two data models.** `schema.sql` still defines the original BJJ pipeline tables (`sessions`,
   `exchanges`, `positions`, `techniques`, `opponents`). The Film Room app does not use them. The `analysis/`,
   `sql/`, `web/`, `powerbi/` folders belong to that pipeline. Keep them, but mark them legacy so the
   product model is clear.
4. **Frontend monolith.** `app.js` is 1155 lines, `training.js` 660, `index.html` 410. No build step, no
   module boundaries, no linting, and every view shares global state. Adding six sport tabs, profiles and
   live modes to this will make it harder to change safely. Split by feature when the next feature needs it.
5. **Server monolith.** `server.py` is 730 lines and mixes routes, auth glue, storage triggers, cache logic,
   and AI calls. AI calls run inside request handlers, so a slow Claude call holds a worker.
6. **Rate limiting is in-process.** It resets on restart and does not work across multiple workers.
   Acceptable for one operator; not for production.
7. **Unpinned dependencies.** `requirements.txt` gives minimum versions only. Pin exact versions and add
   a lock file before anyone else runs the app.
8. **No CI.** Tests run only when someone runs them. Add a workflow that runs `pytest` on every push.
9. **Sport content is unvalidated.** The focus and avoid text for each sport was written without a
   qualified coach reviewing it. It drives what the AI looks for. This is the highest accuracy risk in
   the product today.
10. **Phones need HTTPS for the camera.** Live tracking and live cues will not work on a phone opened over
    plain HTTP. Deployment needs HTTPS before any phone test.

## 5. Recommended stack and justification

| Concern | Choice now | Why | Revisit when |
|---|---|---|---|
| Backend | Flask | Already works, tested, and fits the request-per-action model | Async AI calls or many concurrent live streams |
| Database | SQLite | One operator, small volume, migrations already in place | Multi-user writes or hosting on more than one machine (then PostgreSQL) |
| Frontend | Vanilla JS modules | Works now, no build step | Screen count grows past about ten or state sharing becomes painful (then React or Svelte) |
| Pose estimation | MediaPipe Pose, in the browser, pinned version | 33 landmarks including hands and feet, runs on phones and laptops, no per-frame cost, frames stay on device | A measured accuracy gap against MoveNet on the validation set |
| Voice | Web Speech API (`speechSynthesis`) | Free, works offline on most devices, no data leaves the browser | Quality is unacceptable on target devices (then a paid TTS service, disclosed) |
| Charts | SVG and CSS now | Current charts are simple bars | Trend charts need interaction (then Chart.js, which is MIT licensed) |
| Film review AI | Claude API, behind an interface | Already integrated and produces structured output | A cheaper or local model meets the validation targets |
| Custom movement recognition | Not yet | Needs labelled data first | After Phase 6 validation shows pose rules are not enough (then a small model in TensorFlow.js or PyTorch) |

## 6. Prioritized roadmap

Phases follow the brief's numbering. Each phase ends with tests, a README update and a commit.

- **Phase 1 — Audit.** Done in this document.
- **Phase 2 — Core application.** In progress. This change: add Wrestling; add sport tabs that filter
  Training and prefill the upload sport; show saved-session counts per sport. Deferred to a later Phase 2
  change: athlete profiles (needs the auth decision in §4.1).
- **Phase 3 — AI film review.** Next logical step: motion-aware frame selection (frames chosen where the
  pose changes, plus a fixed baseline), and recorded timestamps on every observation. Event detection is
  research; do not promise it until measured.
- **Phase 4 — Live camera and pose tracking.** Partly done (squat and push-up counting, skeleton overlay).
  Still missing: lighting, visibility and camera-angle checks before a session, and a calibration step.
- **Phase 5 — Voice coaching.** Start with callouts that do not depend on recognition (timed rounds,
  rest timers, numbered combinations read aloud). Completion tracking waits for Phase 6.
- **Phase 6 — Basic movement recognition.** Jab and cross first, guard recovery and stance. Requires a
  labelled clip set and a measured precision and recall before any feedback is shown to the athlete.
- **Phase 7 — MMA recognition.** Hooks, kicks, slips, level changes, sprawls, only where Phase 6 shows
  the approach works.
- **Phase 8 — Personalized coaching.** Profiles, adaptive drills from recurring issues, training plans.
- **Phase 9 — Analytics.** Extends Phase 4's analytics to live sessions and measured reaction times.
- **Phase 10 — Advanced sports.** Muay Thai, kickboxing and wrestling depth, BJJ solo drills, multi-athlete tracking.
- **Phase 11 — Commercial readiness.** Accounts and multi-tenancy, PostgreSQL, deployment, backups,
  privacy notice and data-processing agreements, accessibility audit, cost controls.

## 7. Proposed folder structure

```
app/
  server.py            HTTP routes only (to shrink over time)
  auth.py              access control
  storage.py           private video storage and retention
  coaching.py          AI calls, behind a provider interface
  reports.py           report validation
  disciplines.py       sport definitions (one module per sport later)
  analytics.py         training analytics
  migrations.py        numbered schema migrations
  static/              vanilla JS, one file per feature
    modules/           (planned) shared helpers
tests/
  browser/             synthetic checks run in a browser console
docs/
  AUDIT_AND_ROADMAP.md
```

## 8. Proposed database structure (additions only; no existing table changes)

- `athletes` (id, display_name, experience_level, stance, training_goals, created_at). Single row for the
  operator today; becomes the tenant key in Phase 11.
- `sport_profiles` (athlete_id, sport_key, preferred). Links an athlete to the sports they train.
- `live_sessions` (id, athlete_id, sport_key, exercise, started_at, duration_seconds, reps, notes_json).
  Stores summaries only, never frames.
- `live_session_notes` (session_id, text, repetitions). Notes are estimates and say so.
- `combinations` and `combination_runs` (Phase 5): library entries and completion records, with a
  `recognition_confidence` column so a completion is only recorded when the classifier is confident.

## 9. Testing and validation strategy

- **Automated (every change):** pytest, including contract tests that check the page and the scripts
  agree, privacy tests that check live code makes no network or storage calls, and migration tests.
- **Logic checks in a browser:** synthetic skeletons for tracking rules (`tests/browser/`). These check
  counting and note logic only.
- **Real-world validation (not yet started):** a set of labelled clips per sport, filmed at several camera
  angles, lighting levels, body types and stances. A qualified coach labels the true events and rates
  the feedback. Report precision, recall, false positives, missed events and latency for each movement
  before it is shown to an athlete.
- **Coach review of feedback:** a fixed checklist per sport, scored by a coach on a sample of reports.
  Results go in the README with the sample size.

## 10. Development complexity (relative, not time estimates)

| Feature | Complexity | Main risk |
|---|---|---|
| Wrestling tab and sport tabs | S | Coaching text needs coach review |
| Athlete profiles (single operator) | S | Schema only |
| Multi-user accounts and isolation | XL | Security regressions in every query |
| Motion-aware film sampling | M | Needs a labelled set to prove it helps |
| Live calibration checks | M | Thresholds need the validation clips |
| Voice callouts and timers | M | Speech quality varies by device |
| Movement recognition (jab, cross) | L | Pose alone is weak for fast strikes |
| MMA kick and takedown recognition | XL | Occlusion and camera angle; many false positives likely |
| Adaptive plans and AI coach chat | L | Answers must be grounded in stored records |
| Commercial deployment | XL | Hosting, privacy law, support |

## 11. API cost and local alternatives

- **Film review (measured):** the five stored real reviews on `claude-sonnet-5-5` used 3,407 to 5,876
  input tokens and 488 to 1,575 output tokens. Cost scales with frame count (4 to 7 frames here) and report
  length. A review that samples more frames will cost more; keep frame count bounded.
- **Live cues (estimated from code):** three frames per request, one request every eight seconds, up to
  60 requests per session. A 10-minute session can reach 60 requests. Measure before quoting a cost.
- **Live tracking:** on-device MediaPipe, no per-frame cost. The only cost is the model download on first
  start.
- **Voice:** Web Speech API, no cost. Cost appears only if a paid TTS service is adopted later.
- **Recommendation:** send live cues only if the user opts in and sees the disclosure. Default to
  on-device tracking. Cache nothing live.

## 12. Minimum viable product

What the product can honestly do after Phase 5, with the current codebase:

1. Upload a clip for one of six sports, receive a structured, timestamped review with frame references,
   confidence labels and drill suggestions, and keep it in private history for seven days or until deleted.
2. Compare sessions and see recurring issues from saved reviews, with the counting rules stated.
3. Train a squat or push-up with on-device tracking, a skeleton overlay, and rep counts with form notes.
4. Call numbered combinations aloud with timers and rest periods (no completion tracking).

Not in the MVP: movement recognition, combination completion tracking, adaptive plans, AI chat, and
multi-user accounts. Each needs validation or a decision first.

## 13. Where this audit disagrees with the brief

- **Movement recognition from one webcam will be weak for fast strikes.** Pose landmarks lag and blur on
  punches, and left and right confusion is common. Expect the first recognizer to work on slow, deliberate
  movement only. Measure before claiming any accuracy.
- **Completion tracking depends on recognition.** Callouts can ship before recognition, but the app must
  not say a combination was "completed" until the classifier is validated.
- **Conversational coaching must answer from stored records only.** Otherwise it will invent history.
- **The sport content is a safety and accuracy issue.** Coaching text drives feedback. It needs
  qualified review before it is presented as coaching, and the app should say it is a supplement to a
  coach.
- **"Commercial product" is not only an engineering question.** Video and pose data are personal and
  possibly biometric. A commercial version needs a privacy review and a data-processing agreement with
  the AI provider before any paying user.
- **Do not add React, PostgreSQL or a custom model yet.** Each adds cost and complexity that no current
  measurement justifies.

## 14. Test baseline history

The pass counts quoted during development were measured at different points. Each figure is for the state
named, not one suite growing in place.

| Point | Passed | Skipped | What changed |
|---|---|---|---|
| Phase 4 commit `c8cc582` | 303 | 4 | Analytics, dashboard, comparison, drill practice, review fixes |
| Live tracking commit `bc4935b` | 307 | 4 | +4 contract tests (modes, privacy rule, pinned pose, script order) |
| Sport tabs and Wrestling, first run | 326 | 4 | +`tests/test_sports.py`, Wrestling registry and vocabulary tests, route tests, fixture for Wrestling |
| Sport tabs and Wrestling, final (commit `3f859d1`) | 328 | 4 | +duplicate global-name test, +all-sports count test |
| Phase B, password hashing and migration 6 | 349 | 4 | +15 password tests, +6 migration tests |
| Phase B, user scoping and authorization | 371 | 4 | +22 cross-account authorization tests |

So "326" was a mid-change run on the Phase 2 work, and "307" was the count before any Phase 2 change. The
skipped tests need real media files or a live API key and are never counted as passing.

The 307 to 326 step adds 19 tests, all for Phase 2 (sport registry, sport summary, the sports route, and
the Wrestling rules). The 326 to 328 step adds two regression tests for the history loader bug and for the
All-sports count.

## 15. Phase A and Phase B status

- **Phase A (commit and stabilize):** done. Two commits, each run as its own staged tree before committing.
  Commit 1 = live tracking. Commit 2 = martial arts tabs, Wrestling, history loader fix, sport count API,
  tests and documentation.
- **Phase B (multi-user foundation):** first step done, not committed. Migration 6 (users, athletes, every
  record owned by user 1, verified on a rehearsal copy and then applied to the real database), password
  hashing, per-user scoping of every route and query, and 22 cross-account authorization tests. Still to do:
  registration and password login, account deletion, athlete profile screens, and retiring the shared access code.
