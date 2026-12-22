import { useEffect, useState, type DependencyList } from "react";

export interface Loaded<T> {
  data: T | undefined;
  error: string | null;
  loading: boolean;
}

/** Run an async loader when `deps` change; ignores results that arrive after a newer load started. */
export function useLoad<T>(load: () => Promise<T>, deps: DependencyList): Loaded<T> {
  const [state, setState] = useState<Loaded<T>>({ data: undefined, error: null, loading: true });

  useEffect(() => {
    let current = true;
    setState((s) => ({ ...s, error: null, loading: true }));
    load().then(
      (data) => current && setState({ data, error: null, loading: false }),
      (e: unknown) =>
        current && setState({ data: undefined, error: e instanceof Error ? e.message : "Something went wrong", loading: false }),
    );
    return () => {
      current = false;
    };
  }, deps);

  return state;
}
