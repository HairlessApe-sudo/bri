import type { DemoNode, DemoRecord } from './demo-data';
export type EvidenceOptions = { scope?: string; search?: string; selectedIds?: string[]; profile?: string; question?: string };
export type EvidenceCitation = { id: string; title: string; source: string; version: string; location: string; snippet: string; matchedTerms: string[]; score: number; href: string };
export type EvidenceReport = { title: string; profile: string; question: string; scope: string; method: string; limitation: string; evidence: EvidenceCitation[]; considered: number };
export const intelligenceProfiles: { id: string; title: string; framing: string; prompt: string }[];
export function filterEvidence(records: DemoRecord[], nodes: DemoNode[], options?: EvidenceOptions): DemoRecord[];
export function createEvidenceReport(records: DemoRecord[], nodes: DemoNode[], options?: EvidenceOptions): EvidenceReport;
export function reportText(report: EvidenceReport): string;
