/* Live tracking logic. Pure functions only: no DOM, no network, no storage.
   Input: pose landmarks as {x, y, visibility} in image coordinates (MediaPipe Pose order, 33 points).
   Output: joint angles, repetition counts and form notes.

   These are two-dimensional estimates from one camera. They are not measurements of depth, load or
   injury risk, and every note is worded as something that may be happening, not a diagnosis. */
(function () {
  "use strict";

  const VISIBLE = 0.5;
  const SMOOTHING = 0.4;      // weight of the newest angle in the exponential moving average
  const MIN_REP_GAP_MS = 800; // two repetitions cannot finish closer together than this
  const MIN_DOWN_MS = 300;    // the down phase must last at least this long to count

  const L = { shoulder: 11, elbow: 13, wrist: 15, hip: 23, knee: 25, ankle: 27 };
  const R = { shoulder: 12, elbow: 14, wrist: 16, hip: 24, knee: 26, ankle: 28 };

  function visible(lm, index) {
    const point = lm && lm[index];
    return Boolean(point) && point.visibility >= VISIBLE;
  }

  function allVisible(lm, indices) {
    return indices.every((index) => visible(lm, index));
  }

  /* Angle at vertex b, in degrees, between the segments b->a and b->c. */
  function angleAt(a, b, c) {
    const abx = a.x - b.x;
    const aby = a.y - b.y;
    const cbx = c.x - b.x;
    const cby = c.y - b.y;
    const magnitude = Math.hypot(abx, aby) * Math.hypot(cbx, cby);
    if (!magnitude) return null;
    const cosine = Math.min(1, Math.max(-1, (abx * cbx + aby * cby) / magnitude));
    return (Math.acos(cosine) * 180) / Math.PI;
  }

  /* Average of the sides whose three landmarks are all visible. Null when neither side is usable. */
  function sideAverage(lm, sides, measure) {
    const values = [];
    for (const side of sides) {
      if (!allVisible(lm, side)) continue;
      const value = measure(...side.map((index) => lm[index]));
      if (value !== null && value !== undefined) values.push(value);
    }
    if (!values.length) return null;
    return values.reduce((sum, value) => sum + value, 0) / values.length;
  }

  function midpoint(a, b) {
    return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
  }

  /* Angle of the torso from vertical, in degrees. 0 means upright. */
  function torsoLean(lm) {
    if (!allVisible(lm, [L.shoulder, R.shoulder, L.hip, R.hip])) return null;
    const shoulder = midpoint(lm[L.shoulder], lm[R.shoulder]);
    const hip = midpoint(lm[L.hip], lm[R.hip]);
    const dy = hip.y - shoulder.y;
    const dx = hip.x - shoulder.x;
    if (!dy && !dx) return null;
    return (Math.atan2(Math.abs(dx), Math.abs(dy)) * 180) / Math.PI;
  }

  const EXERCISES = {
    squat: {
      label: "Squat",
      // Knee angle: hip, knee, ankle. Small values mean a deep bend.
      measure(lm) {
        return sideAverage(lm, [[L.hip, L.knee, L.ankle], [R.hip, R.knee, R.ankle]], angleAt);
      },
      down: 110,
      up: 160,
      // Extra measurements taken during each repetition, used for form notes.
      extras(lm) {
        return { lean: torsoLean(lm) };
      },
      notesFor(summary) {
        const notes = [];
        if (summary.minAngle !== null && summary.minAngle > 100) {
          notes.push("The knee bend looked shallow on this rep. Go a little deeper if it feels comfortable.");
        }
        if (summary.maxLean !== null && summary.maxLean > 50) {
          notes.push("The chest may have dropped forward. Try to keep the chest up through the bend.");
        }
        return notes;
      },
    },
    pushup: {
      label: "Push-up",
      // Elbow angle: shoulder, elbow, wrist. Small values mean a deep lowering.
      measure(lm) {
        return sideAverage(lm, [[L.shoulder, L.elbow, L.wrist], [R.shoulder, R.elbow, R.wrist]], angleAt);
      },
      down: 95,
      up: 155,
      extras(lm) {
        // Body line: shoulder, hip, ankle. Close to 180 when the hips are in line with the body.
        return {
          bodyLine: sideAverage(lm, [[L.shoulder, L.hip, L.ankle], [R.shoulder, R.hip, R.ankle]], angleAt),
        };
      },
      notesFor(summary) {
        const notes = [];
        if (summary.minAngle !== null && summary.minAngle > 110) {
          notes.push("The lowering looked short on this rep. Lower a little further if your shoulders allow.");
        }
        if (summary.minBodyLine !== null && summary.minBodyLine < 155) {
          notes.push("The hips may have sagged or lifted out of line. Hold a straight line from head to heels.");
        }
        return notes;
      },
    },
  };

  function exerciseKeys() {
    return Object.keys(EXERCISES);
  }

  /* One tracker per session. Feed it each pose result with the time it was captured. */
  function createTracker(key) {
    const exercise = EXERCISES[key];
    if (!exercise) throw new Error(`Unknown exercise: ${key}`);

    let smoothed = null;
    let phase = "up";
    let reps = 0;
    let downSince = null;
    let lastRepAt = -Infinity;
    let rep = null;
    const notes = new Map();
    let completed = [];

    function resetRep() {
      rep = { minAngle: null, maxLean: null, minBodyLine: null };
    }
    resetRep();

    function recordExtras(extras) {
      if (extras.lean !== undefined && extras.lean !== null) {
        rep.maxLean = rep.maxLean === null ? extras.lean : Math.max(rep.maxLean, extras.lean);
      }
      if (extras.bodyLine !== undefined && extras.bodyLine !== null) {
        rep.minBodyLine = rep.minBodyLine === null ? extras.bodyLine : Math.min(rep.minBodyLine, extras.bodyLine);
      }
    }

    function addNote(text) {
      notes.set(text, (notes.get(text) || 0) + 1);
    }

    /* Returns the current state. status is "not_visible" when the joints this exercise needs are hidden. */
    function update(lm, timeMs) {
      const raw = exercise.measure(lm);
      if (raw === null) {
        return { status: "not_visible", reps, phase, angle: null, notes: [] };
      }
      smoothed = smoothed === null ? raw : SMOOTHING * raw + (1 - SMOOTHING) * smoothed;
      const extras = exercise.extras(lm);

      if (phase === "up" && smoothed < exercise.down) {
        phase = "down";
        downSince = timeMs;
        resetRep();
      }
      if (phase === "down") {
        rep.minAngle = rep.minAngle === null ? smoothed : Math.min(rep.minAngle, smoothed);
        recordExtras(extras);
        if (smoothed > exercise.up) {
          phase = "up";
          const longEnough = timeMs - downSince >= MIN_DOWN_MS;
          const spacedOut = timeMs - lastRepAt >= MIN_REP_GAP_MS;
          if (longEnough && spacedOut) {
            reps += 1;
            lastRepAt = timeMs;
            const repNoteList = exercise.notesFor(rep);
            for (const text of repNoteList) addNote(text);
            completed.push({ number: reps, minAngle: rep.minAngle, notes: repNoteList });
          }
        }
      }
      // Notes shown live describe only the repetition in progress, never the one before it.
      return {
        status: "tracking",
        reps,
        phase,
        angle: smoothed,
        notes: phase === "down" ? exercise.notesFor(rep) : [],
      };
    }

    function summary() {
      const minAngles = completed.map((c) => c.minAngle).filter((v) => v !== null);
      return {
        exercise: exercise.label,
        reps,
        averageBottomAngle: minAngles.length
          ? Math.round(minAngles.reduce((a, b) => a + b, 0) / minAngles.length)
          : null,
        notes: [...notes.entries()].map(([text, count]) => ({ text, repetitions: count })),
      };
    }

    function reset() {
      smoothed = null;
      phase = "up";
      reps = 0;
      downSince = null;
      lastRepAt = -Infinity;
      completed = [];
      notes.clear();
      resetRep();
    }

    return { update, summary, reset };
  }

  window.Tracking = {
    VISIBLE,
    MIN_REP_GAP_MS,
    MIN_DOWN_MS,
    EXERCISES,
    exerciseKeys,
    createTracker,
    angleAt,
  };
})();
