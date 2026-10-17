import { useCallback, useEffect, useRef, useState } from "react";
import { api, subscribeToRunEvents } from "../api/client";
import type { RunSnapshot } from "../api/types";

function acceptSnapshot(current: RunSnapshot | null, incoming: RunSnapshot, expectedId: string) {
  if (incoming.id !== expectedId) return current;
  if (!current || current.id !== expectedId) return incoming;
  if (incoming.active_revision < current.active_revision) return current;
  if (incoming.active_revision === current.active_revision) {
    if (incoming.last_event_seq < current.last_event_seq) return current;
    if (incoming.last_event_seq === current.last_event_seq) {
      const previousUpdated = Date.parse(current.updated_at);
      const nextUpdated = Date.parse(incoming.updated_at);
      if (Number.isFinite(previousUpdated) && Number.isFinite(nextUpdated) && nextUpdated < previousUpdated) return current;
    }
  }
  return incoming;
}

export function useResearchRun(runId: string) {
  const [run, setRun] = useState<RunSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [refreshVersion, setRefreshVersion] = useState(0);
  const generation = useRef(0);

  const refresh = useCallback(async () => {
    const snapshot = await api.getRun(runId);
    if (generation.current > 0) {
      setRun((current) => acceptSnapshot(current, snapshot, runId));
      setError(null);
    }
    return snapshot;
  }, [runId]);

  useEffect(() => {
    let active = true;
    const currentGeneration = generation.current + 1;
    generation.current = currentGeneration;
    setRun(null);
    setConnected(false);
    setLoading(true);
    setError(null);
    api
      .getRun(runId)
      .then((snapshot) => {
        if (active && generation.current === currentGeneration) {
          setRun((current) => acceptSnapshot(current, snapshot, runId));
        }
      })
      .catch((reason: unknown) => {
        if (active && generation.current === currentGeneration) setError(reason instanceof Error ? reason.message : "读取研究记录失败。 ");
      })
      .finally(() => {
        if (active && generation.current === currentGeneration) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [runId, refreshVersion]);

  useEffect(() => {
    if (!run) return;
    const currentGeneration = generation.current;
    const isTerminal = ["completed", "failed", "cancelled"].includes(run.status);
    if (isTerminal) {
      setConnected(false);
      return;
    }
    return subscribeToRunEvents(
      runId,
      run.last_event_seq,
      (event) => {
        if (generation.current !== currentGeneration || event.run_id !== runId) return;
        setRun((current) => {
          if (!current || current.id !== runId || event.seq <= current.last_event_seq) return current;
          const events = current.events.some((item) => item.seq === event.seq)
            ? current.events
            : [...current.events, event].slice(-100);
          return { ...current, last_event_seq: event.seq, events };
        });
        api
          .getRun(runId)
          .then((snapshot) => {
            if (generation.current === currentGeneration) setRun((current) => acceptSnapshot(current, snapshot, runId));
          })
          .catch((reason: unknown) => {
            if (generation.current === currentGeneration) setError(reason instanceof Error ? reason.message : "更新研究进度失败。");
          });
      },
      setConnected,
    );
  }, [runId, run?.id, run?.status === "completed" || run?.status === "failed" || run?.status === "cancelled"]);

  const reload = useCallback(() => setRefreshVersion((version) => version + 1), []);
  return { run, loading, error, connected, refresh, reload };
}
