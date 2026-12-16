// Browser helpers for the Release 4 workspace pages: JSON calls through the server-side workspace forwarder.
export type CallResult<T> = { status: number; ok: boolean; data: T | null; detail: string };

export async function call<T = unknown>(path: string, init: { method?: string; body?: unknown } = {}): Promise<CallResult<T>> {
  try {
    const response = await fetch(`/api/workspace/${path}`, {
      method: init.method ?? 'GET', credentials: 'same-origin', cache: 'no-store',
      headers: init.body !== undefined ? { 'content-type': 'application/json' } : undefined,
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
    });
    let data: unknown = null;
    if (response.status !== 204) { try { data = await response.json(); } catch { data = null; } }
    const detail = typeof (data as { detail?: unknown })?.detail === 'string' ? (data as { detail: string }).detail : '';
    return { status: response.status, ok: response.ok, data: response.ok ? data as T : null, detail: response.ok ? '' : plainError(response.status, detail) };
  } catch {
    return { status: 0, ok: false, data: null, detail: 'BRI could not be reached. Check your connection and try again.' };
  }
}

export function plainError(status: number, detail = ''): string {
  if (status === 401) return 'Your session has ended. Sign in again to continue.';
  if (status === 403) return detail && !/permission|authori[sz]/i.test(detail) ? detail : 'You do not have permission for this action.';
  if (status === 404) return detail || 'Not found.';
  if (status === 409) return detail || 'This action is not possible in the current state.';
  if (status === 413) return 'The file or text is too large.';
  if (status === 422) return detail || 'Some of the information is not valid. Check the form and try again.';
  return 'BRI is temporarily unavailable. Try again in a moment.';
}

export const PERMISSION_LABELS: Record<string, { label: string; hint: string }> = {
  'knowledge:read': { label: 'Read published knowledge', hint: 'Find and read published knowledge in the assigned unit and its sub-units.' },
  'knowledge:propose': { label: 'Contribute knowledge', hint: 'Create, edit and upload knowledge, and submit it for review.' },
  'knowledge:review': { label: 'Review knowledge', hint: 'Approve or reject knowledge submitted by others.' },
  'knowledge:publish': { label: 'Publish knowledge', hint: 'Publish approved knowledge, withdraw or archive it.' },
  'ai_question:ask': { label: 'Ask BRI AI', hint: 'Ask questions answered from published knowledge the user may read.' },
  'organisation:read': { label: 'View organisation structure', hint: 'See departments and teams.' },
};

export const CATEGORY_LABELS: Record<string, string> = {
  policy: 'Policy', procedure: 'Procedure', guidance: 'Guidance', decision: 'Decision', lesson: 'Lesson learned', reference: 'Reference', other: 'Other',
};

export const STATUS_LABELS: Record<string, { label: string; tone: string }> = {
  draft: { label: 'Draft', tone: 'neutral' }, in_review: { label: 'In review', tone: 'pending' }, approved: { label: 'Approved', tone: 'positive' },
  rejected: { label: 'Changes requested', tone: 'warning' }, published: { label: 'Published', tone: 'positive' },
  withdrawn: { label: 'Withdrawn', tone: 'neutral' }, archived: { label: 'Archived', tone: 'neutral' },
};

export type Unit = { node_id: string; node_type: string; name: string; parent_node_id: string | null };

/** Units in tree order with their depth, for indented lists and selects. */
export function unitTree(units: Unit[]): (Unit & { depth: number })[] {
  const children = new Map<string | null, Unit[]>();
  for (const unit of units) children.set(unit.parent_node_id, [...(children.get(unit.parent_node_id) ?? []), unit]);
  for (const list of children.values()) list.sort((a, b) => a.name.localeCompare(b.name));
  const out: (Unit & { depth: number })[] = [];
  const seen = new Set<string>();
  const walk = (parent: string | null, depth: number) => {
    for (const unit of children.get(parent) ?? []) {
      if (seen.has(unit.node_id)) continue;
      seen.add(unit.node_id); out.push({ ...unit, depth }); walk(unit.node_id, depth + 1);
    }
  };
  walk(null, 0);
  return out;
}

export function formatWhen(iso: string | null | undefined): string {
  if (!iso) return '—';
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? '—' : new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Amsterdam' }).format(date);
}
