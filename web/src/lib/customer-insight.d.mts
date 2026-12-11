export type TreeNode = { id: string; type: string; name: string; parentId: string | null; createdAt: string; children: TreeNode[]; detached: boolean };
export declare function nodeTypeLabel(type: string | null | undefined): string;
export declare function buildTree(nodes: { id: string; type: string; name: string; parentId: string | null; createdAt: string }[]): TreeNode[];
export declare function structureSummary(nodes: { type: string }[]): { type: string; label: string; count: number }[];
export declare const AUDIT_FILTERS: ReadonlyArray<readonly [string, string]>;
export declare function shortId(id: string | null | undefined): string;
export declare function formatTimestamp(iso: string): string;
