export class TemplateInputError extends Error {}
export function escapeHtml(value: unknown): string;
export type LayoutBlock = { heading?: string; paragraphs?: string[]; steps?: string[]; button?: { label: string; url: string }; note?: string };
export function renderLayout(input: { preheader: string; title: string; blocks: LayoutBlock[]; footer: string[] }): { html: string; text: string };
export type RenderedEmail = { subject: string; html: string; text: string };
export type AdministratorEmailInput = {
  firstName: string; lastName?: string; customerName: string; email: string; loginUrl: string; supportEmail: string;
  setupUrl?: string; expiresAt?: string; expiresInHours?: number;
};
export const TEMPLATES: Readonly<Record<'customer-administrator-welcome' | 'customer-administrator-activation',
  (input: AdministratorEmailInput, options?: { origin?: string }) => RenderedEmail>>;
export function renderTemplate(name: keyof typeof TEMPLATES, input: AdministratorEmailInput, options?: { origin?: string }): RenderedEmail;
