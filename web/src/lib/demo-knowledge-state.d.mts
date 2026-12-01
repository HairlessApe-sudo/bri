import type { DemoRecord } from './demo-data';
export type KnowledgeFilters = { keyword?: string; classification?: string; status?: string; unit?: string };
export function filterKnowledge<T extends DemoRecord>(records: T[], filters?: KnowledgeFilters): T[];
export function validateSubmission(data: Record<string, string>): Record<string, string>;
export function csvMetadataCell(value: string): string;
export function reviewSubmission<T extends DemoRecord>(record: T, actor: string, decision: string, note: string): T;
