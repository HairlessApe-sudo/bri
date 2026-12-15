export type CheckState = 'met' | 'unmet' | 'unknown' | 'pending-integration';
export type ContractEntry = { id: string; capability: string; method: string; path: string; state: 'available' | 'awaiting-backend' | 'implemented-held'; note?: string };
export type CustomerRow = {
  id: string; name: string; tenantId: string; kind: string;
  activation: string; eligibility: string; activationLabel: string; eligibilityLabel: string; source: string;
};
export type ReadinessCheck = { id: string; label: string; state: CheckState; detail: string };
export type Readiness = { state: 'activated' | 'ready' | 'awaiting-integration' | 'blocked' | 'unknown'; summary: string; checks: ReadinessCheck[] };
export type CustomerDraft = { displayName: string; slug: string; kind: string; primaryContactEmail: string; proposedTenantId: string };
export type FieldErrors = Record<string, string>;
export type Nomination = { displayName: string; email: string };
export type OnboardingDraft = {
  document: 'bri-customer-onboarding-draft'; version: 1; status: 'draft-not-submitted'; submitted: false; notice: string; prepared_at: string;
  customer: (Partial<CustomerDraft> & Record<string, unknown>) | null; administrators: Nomination[]; requires: string[];
};

export const ADMINISTRATOR_FLOOR: number;
export const CONTRACT_CUSTOMERS: readonly { id: string; name: string; tenantId: string; kind: string; statusKey: string }[];
export const activationLabels: Readonly<Record<string, string>>;
export const eligibilityLabels: Readonly<Record<string, string>>;
export const customerAdministrationContract: readonly ContractEntry[];
export const customerKinds: Readonly<Record<string, string>>;
export function contractEntry(id: string): ContractEntry;
export function customerDirectory(context: unknown): CustomerRow[];
export function findCustomer(context: unknown, id: string): CustomerRow | null;
export function activationReadiness(customer: CustomerRow | null, options?: { operationAvailable?: boolean; freshnessMinutes?: number }): Readiness;
export function validateCustomerDraft(input: unknown): { ok: boolean; errors: FieldErrors; draft: CustomerDraft };
export function validateAdministratorNominations(list: unknown): { ok: boolean; errors: FieldErrors[]; form: string; nominations: Nomination[] };
export function onboardingDraftDocument(input: { customer?: Record<string, unknown> | null; administrators?: Nomination[]; preparedAt?: string }): OnboardingDraft;
