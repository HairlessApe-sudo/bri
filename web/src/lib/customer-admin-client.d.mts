export type PreparationTarget = { provider_user_id: string; mailbox: string };
export type PreparationPayload = { first: PreparationTarget; second: PreparationTarget };
export type PreparationOutcome = 'prepared' | 'held' | 'not-enabled' | 'denied' | 'session' | 'invalid' | 'unavailable';
export const PREPARATION_FLAG: string;
export const MAX_PREPARATION_BODY: number;
export function PREPARATION_PATH(tenantId: string): string;
export class PreparationInputError extends Error { field?: string }
export function preparationEnabled(env?: Record<string, string | undefined>): boolean;
export function isPreparationTenant(value: unknown): boolean;
export function parsePreparationPayload(value: unknown): PreparationPayload;
export function parsePreparationReceipt(status: number, body: unknown): { status: 'pending'; principalIds: string[] } | null;
export const preparationOutcomes: Readonly<Record<PreparationOutcome, string>>;
export function preparationOutcomeForStatus(status: number): PreparationOutcome;
