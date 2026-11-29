/* Live tracking view. Runs entirely in the browser: the camera feeds an on-device pose model, the skeleton is
   drawn over the preview, and repetitions are counted by tracking.js. Frames are never uploaded, sent to the
   server or stored. This file makes no network requests and uses no browser storage; a test enforces it. */
(function () {
  "use strict";

  // Pinned, published MediaPipe Pose release, loaded from jsdelivr (an allowed CDN).
  const POSE_VERSION = "0.5.1675469404";
  const POSE_BASE = `https://cdn.jsdelivr.net/npm/@mediapipe/pose@${POSE_VERSION}`;
  const JOINT_NAME = { squat: "Knee angle", pushup: "Elbow angle" };

  const live = {
    pose: null,
    poseLoading: null,
    stream: null,
    running: false,
    busy: false,
    frameId: null,
    tickId: null,
    startedAt: 0,
    exercise: "squat",
    tracker: null,
  };

  const video = () => document.getElementById("trackVideo");
  const canvas = () => document.getElementById("trackCanvas");

  function setStatus(text) {
    document.getElementById("trackStatus").textContent = text;
  }

  function setBusy(running) {
    document.getElementById("trackStart").disabled = running;
    document.getElementById("trackStop").disabled = !running;
    for (const button of document.querySelectorAll("[data-exercise]")) {
      button.disabled = running;
    }
  }

  function friendlyError(err) {
    if (err && err.name === "NotAllowedError") {
      return "Camera permission was refused. Allow the camera for this site, then start again.";
    }
    if (err && err.name === "NotFoundError") {
      return "No camera was found on this device.";
    }
    if (err && err.name === "NotReadableError") {
      return "The camera is in use by another app. Close it and start again.";
    }
    return err && err.message ? err.message : "Live tracking could not start.";
  }

  function requireSecureCamera() {
    if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      throw new Error("Live tracking needs HTTPS or localhost to use the camera. On a phone, open the app over HTTPS. Review mode still works.");
    }
  }

  /* Loads the pose script once. The model files it needs are fetched by the library itself. */
  function loadPoseScript() {
    if (window.Pose) return Promise.resolve();
    if (live.poseLoading) return live.poseLoading;
    live.poseLoading = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = `${POSE_BASE}/pose.js`;
      script.crossOrigin = "anonymous";
      script.onload = () => (window.Pose ? resolve() : reject(new Error("The pose model loaded without its API.")));
      script.onerror = () => {
        live.poseLoading = null;
        reject(new Error("The pose model could not be downloaded. Check your connection and try again. Review mode still works."));
      };
      document.head.append(script);
    });
    return live.poseLoading;
  }

  function createPose() {
    if (live.pose) return live.pose;
    const pose = new window.Pose({ locateFile: (file) => `${POSE_BASE}/${file}` });
    pose.setOptions({
      modelComplexity: 1,
      smoothLandmarks: true,
      minDetectionConfidence: 0.5,
      minTrackingConfidence: 0.5,
    });
    pose.onResults(onResults);
    live.pose = pose;
    return pose;
  }

  function drawSkeleton(points) {
    const c = canvas();
    const ctx = c.getContext("2d");
    ctx.clearRect(0, 0, c.width, c.height);
    if (!points || !points.length) return;
    ctx.lineWidth = Math.max(2, c.width / 160);
    ctx.strokeStyle = "rgba(57, 135, 229, 0.9)";
    for (const [a, b] of window.POSE_CONNECTIONS || []) {
      const p = points[a];
      const q = points[b];
      if (!p || !q || p.visibility < 0.5 || q.visibility < 0.5) continue;
      ctx.beginPath();
      ctx.moveTo(p.x * c.width, p.y * c.height);
      ctx.lineTo(q.x * c.width, q.y * c.height);
      ctx.stroke();
    }
    ctx.fillStyle = "#eb6834";
    for (const p of points) {
      if (p.visibility < 0.5) continue;
      ctx.beginPath();
      ctx.arc(p.x * c.width, p.y * c.height, Math.max(3, c.width / 120), 0, Math.PI * 2);
      ctx.fill();
    }
  }

  function renderNow(out) {
    document.getElementById("trackReps").textContent = String(out.reps);
    if (out.status === "idle") {
      document.getElementById("trackPhase").textContent = "—";
      document.getElementById("trackAngle").textContent = "—";
      document.getElementById("trackNote").replaceChildren();
      return;
    }
    document.getElementById("trackPhase").textContent = out.status === "not_visible"
      ? "—"
      : out.phase === "down" ? "Down" : "Up";
    document.getElementById("trackAngle").textContent = out.angle === null || out.angle === undefined
      ? "—"
      : `${Math.round(out.angle)}°`;
    const note = document.getElementById("trackNote");
    note.replaceChildren(...(out.notes || []).map((text) => {
      const line = document.createElement("span");
      line.textContent = text;
      return line;
    }));
    setStatus(out.status === "not_visible"
      ? "Step back so your whole body is in view."
      : "Tracking. Keep the whole body in view.");
  }

  function onResults(results) {
    if (!live.running) return; // results that arrive after Stop are ignored
    const c = canvas();
    const v = video();
    if (c.width !== v.videoWidth && v.videoWidth) {
      c.width = v.videoWidth;
      c.height = v.videoHeight;
    }
    drawSkeleton(results.poseLandmarks);
    if (!live.tracker) return;
    const out = live.tracker.update(results.poseLandmarks || [], performance.now());
    renderNow(out);
  }

  async function frameLoop() {
    if (!live.running) return;
    if (!live.busy && video().readyState >= 2 && live.pose) {
      live.busy = true;
      try {
        await live.pose.send({ image: video() });
      } catch (err) {
        stop();
        setStatus(friendlyError(err));
        return;
      } finally {
        live.busy = false;
      }
    }
    live.frameId = requestAnimationFrame(frameLoop);
  }

  function tick() {
    const seconds = Math.floor((performance.now() - live.startedAt) / 1000);
    document.getElementById("trackTime").textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  }

  async function start() {
    setBusy(true);
    try {
      requireSecureCamera();
      setStatus("Loading the pose model. The first start can take a moment.");
      await loadPoseScript();
      createPose();
      setStatus("Starting the camera…");
      live.stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false,
      });
      video().srcObject = live.stream;
      await video().play();
      live.tracker = window.Tracking.createTracker(live.exercise);
      live.running = true;
      document.getElementById("trackSummary").replaceChildren();
      live.startedAt = performance.now();
      live.tickId = setInterval(tick, 500);
      setStatus("Starting…");
      frameLoop();
    } catch (err) {
      stop();
      setStatus(friendlyError(err));
    }
  }

  function stop() {
    live.running = false;
    if (live.frameId) cancelAnimationFrame(live.frameId);
    if (live.tickId) clearInterval(live.tickId);
    live.frameId = null;
    live.tickId = null;
    if (live.stream) {
      for (const track of live.stream.getTracks()) track.stop();
      live.stream = null;
    }
    if (video()) video().srcObject = null;
    setBusy(false);
    if (live.tracker) renderSummary(live.tracker.summary());
  }

  function renderSummary(summary) {
    const box = document.getElementById("trackSummary");
    box.replaceChildren();
    const heading = document.createElement("p");
    heading.textContent = summary.reps
      ? `${summary.reps} ${summary.exercise.toLowerCase()} ${summary.reps === 1 ? "repetition" : "repetitions"}`
        + (summary.averageBottomAngle !== null ? `. Average bottom angle ${summary.averageBottomAngle}°.` : ".")
      : `No ${summary.exercise.toLowerCase()} repetitions counted. Check that your whole body is in view.`;
    box.append(heading);
    for (const item of summary.notes) {
      const line = document.createElement("p");
      line.className = "hint";
      line.textContent = `${item.text} Noticed on ${item.repetitions} ${item.repetitions === 1 ? "repetition" : "repetitions"}.`;
      box.append(line);
    }
    if (summary.reps) {
      const check = document.createElement("p");
      check.className = "hint";
      check.textContent = "These notes come from two-dimensional estimates. Check them against how the movement felt.";
      box.append(check);
    }
  }

  function selectExercise(key) {
    live.exercise = key;
    for (const button of document.querySelectorAll("[data-exercise]")) {
      button.setAttribute("aria-pressed", String(button.dataset.exercise === key));
    }
    document.getElementById("trackJointLabel").textContent = JOINT_NAME[key];
    if (live.tracker) live.tracker = window.Tracking.createTracker(key);
    renderNow({ reps: 0, status: "idle", phase: "up", angle: null, notes: [] });
  }

  function showLive(active) {
    if (!active && live.running) stop();
  }

  document.getElementById("trackStart").addEventListener("click", start);
  document.getElementById("trackStop").addEventListener("click", stop);
  document.getElementById("trackReset").addEventListener("click", () => {
    if (live.tracker) live.tracker.reset();
    renderNow({ reps: 0, status: "idle", phase: "up", angle: null, notes: [] });
    document.getElementById("trackSummary").replaceChildren();
    document.getElementById("trackTime").textContent = "0:00";
    setStatus("Count reset. Start tracking when you are ready.");
  });
  for (const button of document.querySelectorAll("[data-exercise]")) {
    button.addEventListener("click", () => selectExercise(button.dataset.exercise));
  }
  renderNow({ reps: 0, status: "idle", phase: "up", angle: null, notes: [] });

  window.LiveTracking = { showLive, stop, selectExercise };
})();
