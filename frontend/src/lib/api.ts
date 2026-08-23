import { useEffect, useState, useSyncExternalStore } from "react";

const BASE = "/api";

// ---------------------------------------------------------------- connection state
const conn = { online: true };
const listeners = new Set<() => void>();

function setOnline(online: boolean) {
  if (conn.online === online) return;
  conn.online = online;
  listeners.forEach((l) => l());
}

/** True while the backend answers; flips false after any failed request. */
export function useConnection(): boolean {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => conn.online,
  );
}

export async function getJson<T = any>(path: string): Promise<T> {
  try {
    const r = await fetch(`${BASE}${path}`);
    if (!r.ok) throw new Error(`${r.status} ${path}`);
    setOnline(true);
    return r.json();
  } catch (e) {
    setOnline(false);
    throw e;
  }
}

export async function post<T = any>(path: string, body?: unknown): Promise<T> {
  try {
    const r = await fetch(`${BASE}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!r.ok) throw new Error(`${r.status} ${path}`);
    setOnline(true);
    return r.json();
  } catch (e) {
    setOnline(false);
    throw e;
  }
}

/** Poll an endpoint on an interval; returns latest payload (kept across errors). */
export function useLive<T = any>(path: string | null, intervalMs = 5000): T | undefined {
  const [data, setData] = useState<T | undefined>(undefined);
  useEffect(() => {
    if (!path) return;
    let alive = true;
    let timer: number | undefined;
    const load = async () => {
      try {
        const j = await getJson<T>(path);
        if (alive) setData(j);
      } catch {
        /* keep last good value */
      }
    };
    load();
    timer = window.setInterval(load, intervalMs);
    return () => {
      alive = false;
      if (timer) clearInterval(timer);
    };
  }, [path, intervalMs]);
  return data;
}
