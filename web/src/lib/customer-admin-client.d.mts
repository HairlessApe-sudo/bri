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
export type LifecycleOutcome = 'created' | 'activated' | 'confirmed' | 'conflict' | 'recovery-prepared' | 'recovery-not-required' | 'below-minimum' | 'held' | 'not-enabled' | 'denied' | 'session' | 'invalid' | 'unavailable';
export type CreationPayload = { tenant_id: string; display_name: string; sector: string; root_name: string };
export const LIFECYCLE_FLAG: string;
export function lifecycleEnabled(env?: Record<string, string | undefined>): boolean;
export function parseCreationPayload(value: unknown): CreationPayload;
export function parseCreationReceipt(status: number, body: unknown, tenant: string): { tenantId: string; reauthenticationRequired: boolean } | null;
export function parseActivationReceipt(status: number, body: unknown, tenant: string): { tenantId: string } | null;
export function parseConfirmationReceipt(status: number, body: unknown): { tenantId: string; firstConfirmation: boolean } | null;
export const lifecycleOutcomes: Readonly<Record<LifecycleOutcome, string>>;
export function lifecycleOutcomeForStatus(status: number, operation: 'create' | 'activate' | 'confirm' | 'recover'): LifecycleOutcome;

export type RecoveryPayload = { provider_user_id: string; mailbox: string };
export function parseRecoveryPayload(value: unknown): RecoveryPayload;
export function parseRecoveryReceipt(status: number, body: unknown): { principalId: string; status: 'pending' } | null;
