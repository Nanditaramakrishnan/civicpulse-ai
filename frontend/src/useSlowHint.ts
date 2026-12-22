import { useEffect, useState } from "react";

/**
 * True once `busy` has lasted longer than `ms`. The API runs on a free server that
 * sleeps when idle, so the first request can take up to a minute; this lets the
 * page say so instead of looking broken.
 */
export function useSlowHint(busy: boolean, ms = 4000): boolean {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (!busy) {
      setSlow(false);
      return;
    }
    const timer = window.setTimeout(() => setSlow(true), ms);
    return () => window.clearTimeout(timer);
  }, [busy, ms]);
  return slow;
}

export const WAKING_UP = "Waking up the free server. The first request can take up to a minute.";
