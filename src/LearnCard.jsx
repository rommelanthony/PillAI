// src/LearnCard.jsx
import React, { useEffect, useMemo, useState } from "react";

/* ---------- XP ----------
   Use the shared gamification engine. This module previously wrote to the bare
   localStorage key "xp" while the Earn tab read "pillai:xp" via lib/storage,
   so every point earned in the quiz was invisible. */
import { recordEvent } from "./gamification/actions.js";
import { apiUrl } from "./apiBase.js";
import { getMyMeds } from "./myMeds.js";

// Goes through recordEvent so the quiz badges see the count too.
function addQuizXP() {
  const { newXP } = recordEvent("quiz_correct");
  // Kept for any listener that still expects the old event.
  window.dispatchEvent(new CustomEvent("xp:updated", { detail: newXP }));
  return newXP;
}

// Question ids already shown this session, so "Next question" moves on.
const seenIds = [];

/* ---------- Component ---------- */
export function LearnCard({ hasReminder, reminderDrug, setActiveTab }) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // one pharmacist-checked MCQ from /api/quiz
  const [mcq, setMcq] = useState(null);     // { id, question, choices[4], correct_index, explanation, source_url }
  const [notice, setNotice] = useState(""); // e.g. no checked questions for this medicine yet
  const [picked, setPicked] = useState(null); // selected index
  const [checked, setChecked] = useState(false);
  const [wasCorrect, setWasCorrect] = useState(false);

  // Quiz on the current reminder's medicine, or any earlier one on this phone.
  const canQuiz = Boolean(hasReminder || getMyMeds().length);

  const friendlyDrug = useMemo(
    () => (reminderDrug ? String(reminderDrug) : "your medicine"),
    [reminderDrug]
  );

  async function fetchOneQuestion() {
    if (!canQuiz) return;

    setLoading(true);
    setError("");
    setNotice("");
    setMcq(null);
    setPicked(null);
    setChecked(false);
    setWasCorrect(false);

    try {
      const res = await fetch(apiUrl("/api/quiz"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        // Only the patient's own medicines: the current reminder first, then
        // earlier ones they set (kept on this phone).
        body: JSON.stringify({
          medicines: [...new Set([reminderDrug, ...getMyMeds()].filter(Boolean))],
          seen: seenIds,
        }),
      });
      const data = await res.json();
      if (data?.status === "ok" && Array.isArray(data.choices) && data.choices.length === 4) {
        if (!seenIds.includes(data.id)) seenIds.push(data.id);
        setMcq(data);
      } else if (data?.status === "none" || data?.status === "unknown") {
        setNotice(data.message);
      } else {
        throw new Error(data?.message || "The quiz is not available right now.");
      }
    } catch (e) {
      console.error(e);
      setError(String(e.message || e));
    } finally {
      setLoading(false);
    }
  }

function checkAnswer() {
  if (!mcq || picked == null) return;
  const correctIndex = mcq.correct_index;
  const isRight = picked === correctIndex;
  setWasCorrect(isRight);
  setChecked(true);
  if (isRight) addQuizXP(); // ✅ +1 XP per correct
}

  function nextQuestion() {
    fetchOneQuestion();
  }

  // Auto-load a question whenever a reminder exists and medicine changes
  useEffect(() => {
    if (hasReminder && reminderDrug) {
      fetchOneQuestion();
    }
  }, [hasReminder, reminderDrug]);

  return (
    <div>
      <h3>📘 Learn</h3>

      {hasReminder ? (
        <p>
          You’ve set a reminder for <strong>{friendlyDrug}</strong>. Explore tips—and answer quick
          questions—while you wait for the next dose.
        </p>
      ) : (
        <p>
          No reminder set yet. You can set one from the <strong>💊 Track</strong> tab.
          <br />
          <button className="send-button" onClick={() => setActiveTab?.("track")}>
            ➕ Set a Med Reminder
          </button>
        </p>
      )}

      <ul style={{ marginTop: "1rem" }}>
        <li>Why adherence matters: fewer missed doses, better outcomes.</li>
        <li>Store medicines safely and check expiry dates.</li>
        <li>Ask a pharmacist before mixing medicines or supplements.</li>
      </ul>

      {/* --- MCQ area --- */}
      {canQuiz && !mcq && !loading && !error && !notice && (
        <div style={{ marginTop: 16 }}>
          <button className="send-button" onClick={fetchOneQuestion}>
            ▶️ Get a question about {hasReminder ? friendlyDrug : "your medicines"}
          </button>
        </div>
      )}

      {loading && <p style={{ marginTop: 16 }}>Finding a question…</p>}
      {notice && <p style={{ marginTop: 16 }}>{notice}</p>}
      {error && <p style={{ color: "crimson" }}>⚠️ {error}</p>}

      {mcq && (
        <div style={{ marginTop: 16 }}>
          <div style={{ fontWeight: 700, marginBottom: 6 }}>🧠 Quick Question{mcq.medicine ? ` about ${mcq.medicine}` : ""}</div>
          {mcq.checked === false && (
            <div style={{ fontSize: "0.85em", marginBottom: 8, padding: "4px 8px", background: "rgba(245,124,0,0.12)", borderRadius: 4 }}>
              ⚠️ This question hasn’t been checked by our pharmacist yet. It comes from the Medsafe leaflet, but please ask your pharmacist if anything doesn’t sound right.
            </div>
          )}
          <div style={{ marginBottom: 10 }}>{mcq.question}</div>

          {mcq.choices.map((c, i) => (
            <label key={i} style={{ display: "block", margin: "6px 0" }}>
              <input
                type="radio"
                name="mcq-choice"
                disabled={checked}
                checked={picked === i}
                onChange={() => setPicked(i)}
              />{" "}
                {c}
            </label>
          ))}

          {!checked ? (
            <button
              className="send-button"
              style={{ marginTop: 12 }}
              disabled={picked == null}
              onClick={checkAnswer}
            >
              Check answer
            </button>
          ) : (
            <div style={{ marginTop: 12 }}>
              <div
                style={{
                  marginBottom: 10,
                  padding: "6px 8px",
                  borderLeft: wasCorrect ? "3px solid #2e7d32" : "3px solid #c62828",
                  background: "rgba(0,0,0,0.04)",
                }}
              >
                {wasCorrect
                  ? "✅ Correct! +1 XP"
                  : `❌ Not quite. Correct answer: ${mcq.choices[mcq.correct_index]}`}
                {mcq.explanation && <div style={{ marginTop: 6 }}>{mcq.explanation}</div>}
                {mcq.source_url && (
                  <div style={{ marginTop: 6, fontSize: "0.85em" }}>
                    From the <a href={mcq.source_url} target="_blank" rel="noreferrer">Medsafe leaflet</a>
                    {mcq.checked ? ", checked by our pharmacist." : " (not checked by our pharmacist yet)."}
                  </div>
                )}
              </div>
              <button className="send-button" onClick={nextQuestion}>
                Next question
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}