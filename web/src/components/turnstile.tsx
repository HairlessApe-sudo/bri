'use client';

import { useEffect, useRef } from 'react';
import { TURNSTILE_SCRIPT } from '@/lib/login-throttle.mjs';

type TurnstileApi = { render: (el: HTMLElement, options: Record<string, unknown>) => string; reset: (id?: string) => void; remove: (id: string) => void };
declare global { interface Window { turnstile?: TurnstileApi } }

let loading: Promise<void> | null = null;
function loadScript() {
  if (window.turnstile) return Promise.resolve();
  loading ??= new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = TURNSTILE_SCRIPT; script.async = true; script.defer = true;
    script.onload = () => resolve(); script.onerror = () => { loading = null; reject(new Error('captcha unavailable')); };
    document.head.appendChild(script);
  });
  return loading;
}

// The token is verified server-side (Supabase Auth for login, the demo-request action
// for demo requests); the browser never decides.
export function Turnstile({ siteKey, onToken, resetSignal, action = 'login' }: { siteKey: string; onToken: (token: string) => void; resetSignal: number; action?: 'login' | 'demo_request' }) {
  const host = useRef<HTMLDivElement>(null);
  const widget = useRef<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    loadScript().then(() => {
      if (cancelled || !host.current || !window.turnstile) return;
      widget.current = window.turnstile.render(host.current, {
        sitekey: siteKey, action, appearance: 'interaction-only',
        callback: (token: string) => onToken(token), 'expired-callback': () => onToken(''), 'error-callback': () => onToken(''),
      });
    }).catch(() => onToken(''));
    return () => { cancelled = true; if (widget.current && window.turnstile) window.turnstile.remove(widget.current); widget.current = null; };
  }, [siteKey, onToken, action]);
  useEffect(() => { if (resetSignal && widget.current && window.turnstile) { onToken(''); window.turnstile.reset(widget.current); } }, [resetSignal, onToken]);
  return <div ref={host} className="captcha-slot" />;
}
