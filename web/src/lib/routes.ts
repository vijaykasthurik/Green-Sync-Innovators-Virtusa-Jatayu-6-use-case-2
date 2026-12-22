export const REVIEW_TABS = ['obligations', 'comparisons', 'changes', 'gaps', 'audit'] as const;
export type ReviewTab = (typeof REVIEW_TABS)[number];

export function commandCenterUrl(): string {
  return '/';
}

export function newAnalysisUrl(): string {
  return '/new';
}

export function liveUrl(runId: string): string {
  return `/runs/${encodeURIComponent(runId)}/live`;
}

export function reviewUrl(runId: string, tab?: ReviewTab, oid?: string): string {
  const base = oid
    ? `/runs/${encodeURIComponent(runId)}/obligations/${encodeURIComponent(oid)}`
    : `/runs/${encodeURIComponent(runId)}`;
  return tab ? `${base}?tab=${encodeURIComponent(tab)}` : base;
}

export function inspectorUrl(runId: string, page = 1): string {
  return `/runs/${encodeURIComponent(runId)}/pages/${page}`;
}
