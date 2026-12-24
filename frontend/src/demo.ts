/**
 * The visitor's demo session, kept in their own browser: the guest citizen's sign-in
 * (saved while they look around as the official) and which answer was theirs.
 *
 * Officials never see who wrote a response; the "Your response" highlight works
 * only because this browser remembers the id it got back when submitting.
 */

const GUEST_TOKEN_KEY = "civicpulse.guestToken";
const MY_ANSWER_KEY = "civicpulse.myAnswer";

export interface MyAnswer {
  surveyId: number;
  responseId: number;
}

// Storage can be unavailable (private mode, blocked site data), so every access is guarded.
function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // Remembered for this page view only.
  }
}

export const getGuestToken = () => read(GUEST_TOKEN_KEY);
export const saveGuestToken = (token: string | null) => write(GUEST_TOKEN_KEY, token);

export function getMyAnswer(): MyAnswer | null {
  try {
    const value = JSON.parse(read(MY_ANSWER_KEY) ?? "null") as MyAnswer | null;
    return value && Number.isInteger(value.surveyId) && Number.isInteger(value.responseId) ? value : null;
  } catch {
    return null;
  }
}

export const saveMyAnswer = (answer: MyAnswer) => write(MY_ANSWER_KEY, JSON.stringify(answer));

export function forgetDemo(): void {
  write(GUEST_TOKEN_KEY, null);
  write(MY_ANSWER_KEY, null);
}

/** Put the visitor's own response first; the rest keep their order. */
export function ownFirst<T extends { id: number }>(items: T[], ownId: number | null | undefined): T[] {
  if (ownId == null) return items;
  const own = items.filter((r) => r.id === ownId);
  return own.length ? [...own, ...items.filter((r) => r.id !== ownId)] : items;
}

/** "in 3 h", "in 25 min": time until the daily AI limit resets. */
export function timeUntil(iso: string, now: Date = new Date()): string {
  const minutes = Math.max(1, Math.round((new Date(iso).getTime() - now.getTime()) / 60_000));
  return minutes < 90 ? `in ${minutes} min` : `in ${Math.round(minutes / 60)} h`;
}
