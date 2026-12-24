import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { api, type ResponseRead, type SurveyRead } from "../api/client";
import { useAuth } from "../auth";
import { DEMO } from "../config";
import { getMyAnswer, saveMyAnswer } from "../demo";
import { useLoad } from "../useLoad";
import { useSlowHint, WAKING_UP } from "../useSlowHint";

const MAX_ANSWER = 500;

/** Demo step 1: answer an open demo survey as a temporary citizen. */
export default function Answer() {
  const { user, checking, startAsCitizen, switchToCitizen } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const slow = useSlowHint(busy);

  async function act(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  if (checking) return <p className="muted center">Loading…</p>;

  if (user?.role !== "citizen") {
    const official = user?.role === "government";
    return (
      <article className="page answer">
        <StepHeader step={1} title="Answer a survey as a citizen" />
        <section className="card">
          <p>
            {official
              ? "You're viewing the demo as the official. Go back to the citizen view to answer (or see) your response."
              : "You'll get a temporary citizen account: no email or password. It and your answer are removed at the end of the day."}
          </p>
          <button
            type="button"
            className="button primary"
            disabled={busy}
            onClick={() => act(async () => (official && (await switchToCitizen())) || startAsCitizen())}
          >
            {busy ? "One moment…" : official ? "Back to the citizen view" : "Start as a citizen"}
          </button>
          {slow && <p className="hint" role="status">{WAKING_UP}</p>}
          {error && <p className="error" role="alert">{error}</p>}
        </section>
      </article>
    );
  }

  return <CitizenAnswer />;
}

function StepHeader({ step, title }: { step: number; title: string }) {
  return (
    <header className="page-head">
      <p className="eyebrow">Demo · step {step} of 3</p>
      <h1>{title}</h1>
    </header>
  );
}

function CitizenAnswer() {
  const page = useLoad(async () => {
    const survey = (await api.openSurveys()).find((s) => s.is_demo) ?? null;
    return { survey, mine: survey ? await api.myResponse(survey.id) : null };
  }, []);

  if (page.error) return <p className="error" role="alert">{page.error}</p>;
  if (!page.data) return <p className="muted">Loading…</p>;
  const { survey, mine } = page.data;

  return (
    <article className="page answer">
      <StepHeader step={1} title="Answer a survey as a citizen" />
      {!survey ? (
        <p className="muted">There's no open demo survey right now.</p>
      ) : (
        <section className="card">
          <h2>{survey.title}</h2>
          <p>{survey.description}</p>
          {survey.policy_context && <p className="muted small">{survey.policy_context}</p>}
          {mine ? <Answered survey={survey} response={mine} /> : <AnswerForm survey={survey} />}
        </section>
      )}
    </article>
  );
}

function AnswerForm({ survey }: { survey: SurveyRead }) {
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState<ResponseRead | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const response = await api.submitResponse(survey.id, text.trim());
      saveMyAnswer({ surveyId: survey.id, responseId: response.id });
      setSent(response);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Your answer wasn't saved.");
    } finally {
      setSaving(false);
    }
  }

  if (sent) return <Answered survey={survey} response={sent} justSent />;

  return (
    <form className="form" onSubmit={submit}>
      <label>
        Your answer
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={MAX_ANSWER}
          rows={5}
          required
          placeholder="What do you think of this proposal, and why?"
        />
        <span className="muted small char-count">
          {text.length} / {MAX_ANSWER}
        </span>
      </label>
      <p className="muted small">
        Every visitor sees demo answers, so links and offensive words aren't accepted. Answers are removed at the end of the day.
      </p>
      <div>
        <button type="submit" className="button primary" disabled={saving || !text.trim()}>
          {saving ? "Sending…" : "Send my answer"}
        </button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
    </form>
  );
}

function Answered({ survey, response, justSent = false }: { survey: SurveyRead; response: ResponseRead; justSent?: boolean }) {
  const { switchToOfficial } = useAuth();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // An answer found again later (e.g. after a refresh) is still this visitor's own.
  useEffect(() => {
    if (getMyAnswer()?.responseId !== response.id) saveMyAnswer({ surveyId: survey.id, responseId: response.id });
  }, [survey.id, response.id]);

  async function toOfficial() {
    setBusy(true);
    setError(null);
    try {
      await switchToOfficial();
      navigate(`/surveys/${survey.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't switch to the official view.");
      setBusy(false);
    }
  }

  return (
    <div className="answered">
      <p className="hint" role="status">
        {justSent ? "Thanks, your answer is in." : "You've answered this survey (one answer per citizen)."}
      </p>
      <blockquote>{response.response_text}</blockquote>
      {DEMO && (
        <>
          <p>Next: see it arrive on the official's side.</p>
          <button type="button" className="button primary" onClick={toOfficial} disabled={busy}>
            {busy ? "Switching…" : "See it as an official →"}
          </button>
        </>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  );
}
