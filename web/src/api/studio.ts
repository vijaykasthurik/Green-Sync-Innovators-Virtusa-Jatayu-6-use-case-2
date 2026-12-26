import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './client';
import type { AnnexSummaryLink, AuditOut, CallRecord, ChangesOut, Metrics, Obligation, PageDetail, PagesTable, RequirementList, ReviewState, TrendPoint } from './types';

const enc = encodeURIComponent;
const done = (s?: string) => s === 'succeeded';

export function useMetrics(id: string | undefined, live = false) {
  return useQuery({
    queryKey: ['metrics', id],
    queryFn: () => api<Metrics>(`/api/studio/runs/${enc(id ?? '')}/metrics`),
    enabled: !!id,
    refetchInterval: (q) => (live && q.state.data && !['succeeded', 'failed', 'cancelled'].includes(q.state.data.status) ? 4000 : false),
  });
}

export function useTrend() {
  return useQuery({ queryKey: ['trend'], queryFn: () => api<TrendPoint[]>('/api/studio/trend') });
}

export function usePagesTable(id: string | undefined) {
  return useQuery({
    queryKey: ['studio-pages', id],
    queryFn: () => api<PagesTable>(`/api/studio/runs/${enc(id ?? '')}/pages`),
    enabled: !!id,
    refetchInterval: (q) => (q.state.data && !q.state.data.ready ? 800 : false),
  });
}

export function usePageDetail(id: string | undefined, page: number | undefined, ready: boolean) {
  return useQuery({
    queryKey: ['studio-page', id, page],
    queryFn: () => api<PageDetail>(`/api/studio/runs/${enc(id ?? '')}/pages/${page}`),
    enabled: !!id && !!page && ready,
  });
}

export function useObligations(id: string | undefined, status: string | undefined) {
  return useQuery({
    queryKey: ['obligations', id],
    queryFn: () => api<Obligation[]>(`/api/studio/runs/${enc(id ?? '')}/obligations`),
    enabled: !!id && done(status),
  });
}

export function useAnnexLinks(id: string | undefined, status: string | undefined) {
  return useQuery({
    queryKey: ['annex-links', id],
    queryFn: () => api<AnnexSummaryLink[]>(`/api/studio/runs/${enc(id ?? '')}/annex-links`),
    enabled: !!id && done(status),
  });
}

export function useCalls(id: string | undefined, status: string | undefined) {
  return useQuery({
    queryKey: ['calls', id],
    queryFn: () => api<CallRecord[]>(`/api/studio/runs/${enc(id ?? '')}/calls`),
    enabled: !!id && done(status),
  });
}

export function useGaps(id: string | undefined, status: string | undefined) {
  return useQuery({
    queryKey: ['requirements', id],
    queryFn: () => api<RequirementList>(`/api/runs/${enc(id ?? '')}/requirements`),
    enabled: !!id && done(status),
  });
}

export function useChangesS(id: string | undefined, status: string | undefined) {
  return useQuery({
    queryKey: ['changes', id],
    queryFn: () => api<ChangesOut>(`/api/runs/${enc(id ?? '')}/changes`),
    enabled: !!id && done(status),
  });
}

export function useAuditS(id: string | undefined) {
  return useQuery({ queryKey: ['audit', id], queryFn: () => api<AuditOut>(`/api/runs/${enc(id ?? '')}/audit`), enabled: !!id });
}

export function useReviews(id: string | undefined) {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ['reviews', id],
    queryFn: () => api<ReviewState>(`/api/studio/runs/${enc(id ?? '')}/reviews`),
    enabled: !!id,
  });
  const m = useMutation({
    mutationFn: (v: { page: number; reviewed: boolean }) => api<ReviewState>(`/api/studio/runs/${enc(id ?? '')}/reviews`, { json: v }),
    onSuccess: (data) => {
      qc.setQueryData(['reviews', id], data);
      void qc.invalidateQueries({ queryKey: ['studio-pages', id] });
    },
  });
  return { ...q, set: m };
}

export const pageImage = (id: string, page: number, dpi = 110) => `/api/studio/runs/${enc(id)}/pages/${page}/image?dpi=${dpi}`;
