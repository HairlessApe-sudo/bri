'use client';

import { useEffect, useState } from 'react';
import { useRemote } from '@/components/data-state';
import { CONNECTION, connectionStatus } from '@/lib/customer-workspace.mjs';

type Health = { status: string };

/** Customer-facing connection indicator: green connected, amber connecting/unavailable, red error. */
export function ConnectionStatus({ compact = false }: { compact?: boolean }) {
  const [attempt, setAttempt] = useState(0);
  const [failures, setFailures] = useState(0);
  const [last, setLast] = useState<typeof CONNECTION.CONNECTED | null>(null);
  const health = useRemote<Health>('/api/bri/health', attempt);
  const settled = !health.loading;
  const healthy = settled && health.data?.status === 'ok' && !health.error;
  const current = settled ? connectionStatus({ loading: false, data: health.data, error: health.error, failures }) : null;
  useEffect(() => {
    if (!settled) return;
    setLast(current);
    // Re-check sooner while unhealthy; quietly every two minutes otherwise.
    const timer = window.setTimeout(() => {
      setFailures((count) => (healthy ? 0 : count + 1));
      setAttempt((value) => value + 1);
    }, healthy ? 120_000 : 10_000);
    return () => window.clearTimeout(timer);
  }, [settled, healthy, attempt, current?.state]);
  // While a re-check is in flight, keep showing the last known state rather than "Connecting".
  const status = current ?? last ?? CONNECTION.CONNECTING;
  return <span className={`connection-status tone-${status.tone}${compact ? ' compact' : ''}`} role="status" aria-live="polite" data-connection={status.state}>
    <i aria-hidden="true" /><span><strong>{status.label}</strong>{!compact && <small>{status.detail}</small>}</span>
  </span>;
}
