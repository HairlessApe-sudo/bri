export type AnswerProfile = { id: string; name: string; version: string; report: string[] };
export declare const ANSWER_PROFILES: readonly AnswerProfile[];
export declare const REASONS: Readonly<Record<string, string>>;
export declare class AnswerInputError extends Error {}
export declare function parseQuestion(value: unknown): { question: string; scope_node_id: string; profile_id: string };
export type AnswerEvidence = { citation: string; recordId: string; title: string; text: string; sourceLocation: string; sourceVersion: string; sourceVersionId: string; sha256: string; masked: Record<string, number> };
export type AnswerResult = {
  status: 'answered' | 'insufficient_evidence' | 'abstained'; generation: 'deterministic' | 'external-model'; reason: string | null;
  question: string; scopeId: string; profile: { id: string; version: string }; generatedAt: string;
  answer: null | { status: string; summary: string; findings: { text: string; quote: string; citations: string[] }[]; conflicts: { text: string; citations: string[] }[]; gaps: string[]; assumptions: string[]; humanDecisions: string[] };
  evidence: AnswerEvidence[]; provider: null | { service: string; configVersion: string; masked: boolean }; usage: null | { inputBytes: number; outputBytes: number }; cost: string | null;
};
export declare function parseAnswerResponse(body: unknown): AnswerResult;
export declare function generationLabel(generation: string): string;
export declare function formatAnswerMarkdown(result: AnswerResult, options?: { scopeName?: string }): string;
export declare function answerReportJson(result: AnswerResult): Record<string, unknown>;

export function maskedSummary(masked: Record<string, number>): string;
export function isAiOff(reason: string | null): boolean;
