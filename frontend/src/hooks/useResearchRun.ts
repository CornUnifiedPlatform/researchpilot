import { useCallback, useEffect, useRef, useState } from "react";
import { api, subscribeToRunEvents } from "../api/client";
import type { RunSnapshot } from "../api/types";

export function acceptSnapshot(current: RunSnapshot | null, incoming: RunSnapshot, expectedId: string) {
  if (incoming.id !== expectedId) return current;
  if (!current || current.id !== expectedId) return incoming;
  if (incoming.state_version < current.state_version) return current;
  if (incoming.active_revision < current.active_revision) return current;
  if (incoming.state_version === current.state_version && incoming.last_event_seq < current.last_event_seq) return current;
  return incoming;
}

export function useResearchRun(runId: string) {
  const [run, setRun] = useState<RunSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const generation = useRef(0);
  const snapshotRef = useRef<RunSnapshot | null>(null);
  snapshotRef.current = run;

  const applySnapshot = useCallback((snapshot: RunSnapshot) => {
    setRun((current) => acceptSnapshot(current, snapshot, runId));
  }, [runId]);

  const refresh = useCallback(async () => {
    const startedGeneration = generation.current;
    try {
      const snapshot = await api.getRun(runId);
      if (generation.current === startedGeneration) {
        applySnapshot(snapshot);
        setError(null);
      }
      return snapshot;
    } catch (reason) {
      if (generation.current === startedGeneration) setError(reason instanceof Error ? reason.message : "更新研究记录失败。");
      throw reason;
    }
  }, [runId, applySnapshot]);

  useEffect(() => {
    const currentGeneration = ++generation.current;
    setRun(null);
    setConnected(false);
    setLoading(true);
    setError(null);
    void refresh().catch(() => undefined).finally(() => {
      if (generation.current === currentGeneration) setLoading(false);
    });
    return () => { generation.current += 1; };
  }, [runId, refresh]);

  const live = run?.id === runId && !["completed", "failed", "cancelled"].includes(run.status);
  useEffect(() => {
    if (!live) { setConnected(false); return; }
    const currentGeneration = generation.current;
    let stopped = false;
    let refreshTimer: number | undefined;
    let inFlight = false;
    let pending = false;
    const sync = async () => {
      if (stopped || generation.current !== currentGeneration) return;
      if (inFlight) { pending = true; return; }
      inFlight = true;
      try { await refresh(); } catch { /* refresh retains a visible error */ }
      finally {
        inFlight = false;
        if (pending && !stopped) { pending = false; refreshTimer = window.setTimeout(() => void sync(), 100); }
      }
    };
    const unsubscribe = subscribeToRunEvents(runId, snapshotRef.current?.last_event_seq ?? 0,
      () => {
        if (refreshTimer !== undefined) window.clearTimeout(refreshTimer);
        refreshTimer = window.setTimeout(() => void sync(), 120);
      },
      (value) => {
        if (stopped || generation.current !== currentGeneration) return;
        setConnected(value);
        if (value) void sync();
      },
    );
    return () => { stopped = true; unsubscribe(); window.clearTimeout(refreshTimer); };
  }, [runId, live, refresh]);

  return { run, loading, error, connected, refresh, applySnapshot };
}
