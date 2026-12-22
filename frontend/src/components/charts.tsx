/**
 * Small hand-made charts. Colors come from the --sentiment-* tokens in styles.css
 * (validated for color-blind separation in light and dark). Every color is paired
 * with a visible text label, so nothing relies on color alone.
 */
import type { Sentiment } from "../api/client";
import { formatDay, plural, SENTIMENT_LABEL, SENTIMENTS } from "../labels";

type Counts = Partial<Record<Sentiment, number>>;

function pct(count: number, total: number): string {
  return total ? `${Math.round((100 * count) / total)}%` : "0%";
}

/** One horizontal bar split by sentiment. Segments show their count and share on hover. */
export function SentimentStack({ counts, label }: { counts: Counts; label: string }) {
  const total = SENTIMENTS.reduce((sum, s) => sum + (counts[s] ?? 0), 0);
  return (
    <div className="stack-bar" role="img" aria-label={label}>
      {SENTIMENTS.filter((s) => (counts[s] ?? 0) > 0).map((s) => (
        <span
          key={s}
          className={`seg sentiment-${s}`}
          style={{ flexGrow: counts[s] }}
          data-tip={`${SENTIMENT_LABEL[s]}: ${counts[s]} (${pct(counts[s]!, total)})`}
        />
      ))}
    </div>
  );
}

interface SentimentLegendProps {
  counts: Counts;
  active: Sentiment | null;
  onSelect: (sentiment: Sentiment | null) => void;
}

/** Legend that doubles as the sentiment filter. */
export function SentimentLegend({ counts, active, onSelect }: SentimentLegendProps) {
  const total = SENTIMENTS.reduce((sum, s) => sum + (counts[s] ?? 0), 0);
  return (
    <ul className="legend">
      {SENTIMENTS.map((s) => (
        <li key={s}>
          <button
            type="button"
            className="legend-item"
            aria-pressed={active === s}
            onClick={() => onSelect(active === s ? null : s)}
          >
            <span className={`swatch sentiment-${s}`} aria-hidden="true" />
            <span className="legend-name">{SENTIMENT_LABEL[s]}</span>
            <span className="legend-value">
              {counts[s] ?? 0} <span className="muted">· {pct(counts[s] ?? 0, total)}</span>
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

interface DailyCount {
  date: string;
  responses: number;
}

/** Responses per UTC day as bars, with a hover tooltip and a screen-reader table. */
export function DailyChart({ days }: { days: DailyCount[] }) {
  if (days.length === 0) return <p className="muted">No responses yet.</p>;
  const max = Math.max(...days.map((d) => d.responses));
  return (
    <figure className="daily">
      <div className="daily-plot" aria-hidden="true">
        <span className="daily-max">{max}</span>
        <div className="daily-bars">
          {days.map((d) => (
            <span key={d.date} className="daily-slot" data-tip={`${formatDay(d.date)}: ${plural(d.responses, "response")}`}>
              {d.responses > 0 && <span className="daily-bar" style={{ height: `${(100 * d.responses) / max}%` }} />}
            </span>
          ))}
        </div>
      </div>
      <figcaption className="daily-axis" aria-hidden="true">
        <span>{formatDay(days[0].date)}</span>
        <span>{formatDay(days[days.length - 1].date)}</span>
      </figcaption>
      <table className="sr-only">
        <caption>Responses per day (UTC)</caption>
        <thead>
          <tr>
            <th scope="col">Day</th>
            <th scope="col">Responses</th>
          </tr>
        </thead>
        <tbody>
          {days.map((d) => (
            <tr key={d.date}>
              <td>{formatDay(d.date)}</td>
              <td>{d.responses}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
