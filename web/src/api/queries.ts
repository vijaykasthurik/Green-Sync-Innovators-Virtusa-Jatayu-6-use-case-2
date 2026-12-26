import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './client';
import type {
  UiEvent,
  AuditOut,
  ChangeRows,
  ChangesOut,
  ComparisonPlan,
  ComparisonsOut,
  DecisionRecord,
  PagesOut,
  ReferenceOut,
  RequirementDetail,
  RequirementList,
  Rollouts,
  RuleDraft,
  RuleList,
  RulePaths,
  RunList,
  RunSummary,
  StoredPolicies,
  Upload,
} from './types';

const enc = encodeURIComponent;

export const keys = {
  run: (id: string) => ['run', id] as const,
  runs: (params: string) => ['runs', params] as const,
};

export function useRun(id: string | undefined, live = false) {
  return useQuery({
    queryKey: keys.run(id ?? ''),
    queryFn: () => api<RunSummary>(`/api/runs/${enc(id ?? '')}`),
    enabled: !!id,
    refetchInterval: (q) => {
      const s = q.state.data?.status;
      if (!live) return false;
      return s === 'queued' || s === 'starting' || s === 'running' ? 4000 : false;
    },
  });
}

export function useRuns(params: Record<string, string | number | boolean | undefined> = {}, poll = false) {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== '' && v !== false) qs.set(k, String(v));
  const s = qs.toString();
  return useQuery({
    queryKey: keys.runs(s),
    queryFn: () => api<RunList>(`/api/runs${s ? `?${s}` : ''}`),
    refetchInterval: poll ? 5000 : false,
  });
}

/** Every rule in the store with its live version, so no screen has to name one itself. */
/** The run's recorded events: what happened, and when. */
export function useRunHistory(id: string | undefined) {
  return useQuery({
    queryKey: ['run-events', id],
    queryFn: () => api<UiEvent[]>(`/api/studio/runs/${enc(id ?? '')}/events`),
    enabled: !!id,
  });
}

export function useRules() {
  return useQuery({ queryKey: ['rules'], queryFn: () => api<RuleList>('/api/rules') });
}

/** Every suggested change in every finished check, with what the API lets this person do about it. */
export function useAllChanges() {
  return useQuery({ queryKey: ['overview', 'changes'], queryFn: () => api<ChangeRows>('/api/overview/changes') });
}

/** Where each rule version stands, from draft to rollback. */
export function useRulePaths() {
  return useQuery({ queryKey: ['overview', 'paths'], queryFn: () => api<RulePaths>('/api/overview/paths') });
}

export function useRollouts() {
  return useQuery({ queryKey: ['overview', 'rollouts'], queryFn: () => api<Rollouts>('/api/overview/rollouts') });
}

const ready = (status: string | undefined) => status === 'succeeded';

export function useRequirements(id: string, status: string | undefined) {
  return useQuery({
    queryKey: ['requirements', id],
    queryFn: () => api<RequirementList>(`/api/runs/${enc(id)}/requirements`),
    enabled: ready(status),
  });
}

export function useRequirement(id: string, rid: string | null) {
  return useQuery({
    queryKey: ['requirement', id, rid],
    queryFn: () => api<RequirementDetail>(`/api/runs/${enc(id)}/requirements/${enc(rid ?? '')}`),
    enabled: !!rid,
  });
}

export function useComparisons(id: string, status: string | undefined) {
  return useQuery({
    queryKey: ['comparisons', id],
    queryFn: () => api<ComparisonsOut>(`/api/runs/${enc(id)}/comparisons`),
    enabled: ready(status),
  });
}

export function useChanges(id: string, status: string | undefined) {
  return useQuery({
    queryKey: ['changes', id],
    queryFn: () => api<ChangesOut>(`/api/runs/${enc(id)}/changes`),
    enabled: ready(status),
  });
}

export function usePages(id: string) {
  return useQuery({ queryKey: ['pages', id], queryFn: () => api<PagesOut>(`/api/runs/${enc(id)}/pages`) });
}

export function useAudit(id: string | undefined) {
  return useQuery({
    queryKey: ['audit', id],
    queryFn: () => api<AuditOut>(`/api/runs/${enc(id ?? '')}/audit`),
    enabled: !!id,
  });
}

export function useReference() {
  return useQuery({ queryKey: ['reference'], queryFn: () => api<ReferenceOut>('/api/reference') });
}

/** The stored bank policies a new check may use. */
export function usePoliciesToChoose() {
  return useQuery({ queryKey: ['analysis', 'policies'], queryFn: () => api<StoredPolicies>('/api/analysis/policies') });
}

/** Which comparisons a check started now would make. `null`: nobody chose a policy. */
export function useComparisonPlan(policy: string | null | undefined) {
  return useQuery({
    queryKey: ['analysis', 'plan', policy],
    queryFn: () => api<ComparisonPlan>(`/api/analysis/plan${policy ? `?policy=${enc(policy)}` : ''}`),
    enabled: policy !== undefined,
  });
}

export function useUpload(token: string | null) {
  return useQuery({
    queryKey: ['upload', token],
    queryFn: () => api<Upload>(`/api/uploads/${enc(token ?? '')}`),
    enabled: !!token,
    refetchInterval: (q) => (q.state.data && !q.state.data.classify_done && !q.state.data.classify_error ? 700 : false),
  });
}

export function useDecision(runId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { changeId: string; decision: 'approve' | 'reject'; note: string }) =>
      api<DecisionRecord>(`/api/runs/${enc(runId)}/changes/${enc(v.changeId)}/decision`, {
        json: { decision: v.decision, note: v.note },
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['changes', runId] });
      void qc.invalidateQueries({ queryKey: ['audit', runId] });
      void qc.invalidateQueries({ queryKey: keys.run(runId) });
      void qc.invalidateQueries({ queryKey: ['runs'] });
      void qc.invalidateQueries({ queryKey: ['overview'] });
    },
  });
}

export function useRuleDraft(runId: string, changeId: string) {
  return useQuery({
    queryKey: ['rule-draft', runId, changeId],
    queryFn: () => api<RuleDraft>(`/api/runs/${enc(runId)}/changes/${enc(changeId)}/draft`),
  });
}

/** Confirms the exact rule the person was shown; the API refuses if it has changed since. */
export function useCreateRuleDraft(runId: string, changeId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (shown: { dsl: string; parent_version: number }) =>
      api<RuleDraft>(`/api/runs/${enc(runId)}/changes/${enc(changeId)}/draft`, { method: 'POST', json: shown }),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['rule-draft', runId] });
      void qc.invalidateQueries({ queryKey: ['audit', runId] });
      void qc.invalidateQueries({ queryKey: ['gate2-waiting'] });
      void qc.invalidateQueries({ queryKey: ['overview'] });
    },
  });
}

export function useCancel(runId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<RunSummary>(`/api/runs/${enc(runId)}/cancel`, { method: 'POST' }),
    onSuccess: (data) => {
      qc.setQueryData(keys.run(runId), data);
      void qc.invalidateQueries({ queryKey: ['runs'] });
    },
  });
}
