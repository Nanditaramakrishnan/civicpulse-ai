import type { SurveyRead } from "../api/client";

const STATUS_LABEL: Record<SurveyRead["status"], string> = { draft: "Draft", open: "Open", closed: "Closed" };

export function StatusBadge({ status }: { status: SurveyRead["status"] }) {
  return <span className={`pill status-${status}`}>{STATUS_LABEL[status]}</span>;
}

/** Whether the AI numbers still describe today's responses. Icon + text, never color alone. */
export function FreshnessBadge({ current }: { current: boolean | null | undefined }) {
  if (current === null || current === undefined) {
    return <span className="pill fresh-none">Not analysed</span>;
  }
  return current ? (
    <span className="pill fresh-current">
      <span aria-hidden="true">✓</span> Current
    </span>
  ) : (
    <span className="pill fresh-stale" title="Responses were added, edited or withdrawn after this report">
      <span aria-hidden="true">!</span> Outdated
    </span>
  );
}

export function SignalPill({ label }: { label: string }) {
  return (
    <span className="pill signal" title="Advisory only">
      {label}
    </span>
  );
}
