/* Synthetic checks for app/static/tracking.js. Run them in the browser console on any page of the app
   after loading tracking.js (for example, open the app, press F12, paste this file, press Enter).
   Every skeleton here is SYNTHETIC: generated coordinates, not a person on camera. These checks cover the
   counting and note rules only. They do not test whether the pose model finds a real person. */
(async function trackingChecks() {
  if (!window.Tracking) {
    (0, eval)(await (await fetch("/tracking.js")).text());
  }
  const T = window.Tracking;
  const point = (x, y, visibility = 1) => ({ x, y, visibility });
  const blank = () => Array.from({ length: 33 }, () => point(0.5, 0.5, 0));

  // Knee angle theta at the knee: hip above the knee, ankle placed so the angle equals theta.
  function legPose(theta) {
    const lm = blank();
    const rad = (theta * Math.PI) / 180;
    const knee = point(0.5, 0.6);
    const hip = point(0.5, 0.4);
    const ankle = point(0.5 + 0.2 * Math.sin(rad), 0.6 - 0.2 * Math.cos(rad));
    lm[11] = point(0.5, 0.2);
    lm[12] = point(0.5, 0.2);
    lm[23] = hip; lm[24] = hip; lm[25] = knee; lm[26] = knee; lm[27] = ankle; lm[28] = ankle;
    return lm;
  }

  // Elbow angle theta at the elbow, with a straight body line unless the hips are moved.
  function armPose(theta, sagHip = false) {
    const lm = blank();
    const rad = (theta * Math.PI) / 180;
    const elbow = point(0.5, 0.5);
    const shoulder = point(0.5, 0.3);
    const wrist = point(0.5 + 0.2 * Math.sin(rad), 0.5 - 0.2 * Math.cos(rad));
    const hip = sagHip ? point(0.6, 0.7) : point(0.5, 0.7);
    const ankle = point(0.5, 0.9);
    for (const i of [11, 12]) lm[i] = shoulder;
    for (const i of [13, 14]) lm[i] = elbow;
    for (const i of [15, 16]) lm[i] = wrist;
    for (const i of [23, 24]) lm[i] = hip;
    for (const i of [27, 28]) lm[i] = ankle;
    return lm;
  }

  const results = [];
  const check = (name, ok, detail = "") => results.push(`${ok ? "PASS" : "FAIL"} ${name}${detail ? " — " + detail : ""}`);
  function feed(tracker, frames, startMs) {
    let t = startMs;
    for (const lm of frames) { tracker.update(lm, t); t += 33; }
    return t;
  }
  const reps = (theta, n = 20) => Array(n).fill(legPose(theta));

  {
    const tr = T.createTracker("squat");
    let t = feed(tr, reps(175), 0);
    t = feed(tr, reps(90), t);
    t = feed(tr, reps(175), t);
    t = feed(tr, reps(90), t + 1000);
    feed(tr, reps(175), t);
    check("two squats are counted", tr.summary().reps === 2, `reps=${tr.summary().reps}`);
  }
  {
    const tr = T.createTracker("squat");
    feed(tr, reps(175, 60), 0);
    check("standing still counts nothing", tr.summary().reps === 0);
  }
  {
    const tr = T.createTracker("squat");
    const jitter = [];
    for (let i = 0; i < 40; i++) jitter.push(legPose(i % 2 ? 104 : 116));
    let t = feed(tr, reps(175), 0);
    t = feed(tr, jitter, t);
    feed(tr, reps(175, 20), t);
    check("threshold jitter is not double counted", tr.summary().reps <= 1, `reps=${tr.summary().reps}`);
  }
  {
    const tr = T.createTracker("squat");
    let t = feed(tr, reps(175), 0);
    t = feed(tr, [legPose(90), legPose(90)], t);
    feed(tr, reps(175), t);
    check("a brief dip is not a repetition", tr.summary().reps === 0);
  }
  {
    const tr = T.createTracker("squat");
    const hidden = legPose(175).map((p) => ({ ...p, visibility: 0 }));
    check("hidden legs report not_visible", tr.update(hidden, 0).status === "not_visible");
  }
  {
    const tr = T.createTracker("squat");
    let t = feed(tr, reps(175), 0);
    t = feed(tr, reps(105, 25), t);
    feed(tr, reps(175, 25), t);
    const s = tr.summary();
    check("shallow bottom adds the depth note", s.reps === 1 && s.notes.some((n) => /deeper/.test(n.text)));
  }
  {
    const tr = T.createTracker("pushup");
    let t = feed(tr, Array(20).fill(armPose(170)), 0);
    t = feed(tr, Array(20).fill(armPose(85)), t);
    feed(tr, Array(20).fill(armPose(170)), t);
    check("push-up repetition is counted", tr.summary().reps === 1);
  }
  {
    const tr = T.createTracker("pushup");
    let t = feed(tr, Array(20).fill(armPose(170)), 0);
    t = feed(tr, Array(20).fill(armPose(85, true)), t);
    feed(tr, Array(20).fill(armPose(170)), t);
    check("sagging hips add the body-line note", tr.summary().notes.some((n) => /hips/.test(n.text)));
  }
  check("a straight body line measures 180 degrees", Math.round(T.angleAt({ x: 0.5, y: 0.3 }, { x: 0.5, y: 0.7 }, { x: 0.5, y: 0.9 })) === 180);
  {
    const tr = T.createTracker("squat");
    let t = feed(tr, reps(175), 0);
    t = feed(tr, reps(90), t);
    feed(tr, reps(175), t);
    tr.reset();
    check("reset clears counts and notes", tr.summary().reps === 0 && tr.summary().notes.length === 0);
  }
  {
    let threw = false;
    try { T.createTracker("deadlift"); } catch (e) { threw = true; }
    check("unknown exercise is refused", threw);
  }
  const failures = results.filter((line) => line.startsWith("FAIL"));
  console.log(results.join("\n"));
  console.log(failures.length ? `${failures.length} check(s) failed` : `All ${results.length} synthetic checks passed`);
  return results;
})();
