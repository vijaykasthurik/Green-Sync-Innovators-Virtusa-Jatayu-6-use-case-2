import { useQuery, useQueryClient } from '@tanstack/react-query';
import { FileUp, ShieldAlert } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { api, isApiError } from '@/api/client';
import { Btn, Chip, HoldButton, Label, Loading, Mono, useWait } from '@/ui/kit';

export interface PolicyItem {
  sha256: string;
  short_sha: string;
  name: string;
  filename: string;
  version: number;
  status: 'active' | 'superseded' | 'withdrawn' | string;
  uploaded_at: string;
  uploaded_by: string;
  page_count: number | null;
  clause_count: number | null;
  parsed_at: string | null;
  embedding_backend: string | null;
  error: string | null;
  used_by_runs: string[];
}

interface PoliciesResponse {
  policies: PolicyItem[];
  active_sha256: string | null;
  has_any: boolean;
}

interface PolicyEvent {
  ts?: string;
  stage: string;
  page: number | null;
  status: string;
  detail: string;
}

export function BankPoliciesPanel() {
  const qc = useQueryClient();
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [name, setName] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [busySha, setBusySha] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ tone: 'ok' | 'bad'; text: string } | null>(null);
  const [streamingSha, setStreamingSha] = useState<string | null>(null);
  const [events, setEvents] = useState<PolicyEvent[]>([]);

  const q = useQuery<PoliciesResponse>({
    queryKey: ['admin-policies'],
    queryFn: () => api<PoliciesResponse>('/api/admin/policies'),
  });
  const wait = useWait(q.isLoading);

  useEffect(() => {
    if (!streamingSha || typeof EventSource === 'undefined') return;
    const es = new EventSource(`/api/admin/policies/${encodeURIComponent(streamingSha)}/events`, {
      withCredentials: true,
    });
    es.addEventListener('policy', (ev) => {
      try {
        const parsed = JSON.parse((ev as MessageEvent<string>).data) as PolicyEvent;
        setEvents((prev) => [...prev, parsed]);
        if (parsed.stage === 'done' || parsed.stage === 'error') {
          es.close();
          setStreamingSha(null);
          void qc.invalidateQueries({ queryKey: ['admin-policies'] });
        }
      } catch {
        // ignore malformed event frames
      }
    });
    es.onerror = () => {
      es.close();
      setStreamingSha(null);
    };
    return () => es.close();
  }, [streamingSha, qc]);

  const upload = async () => {
    if (!file) {
      setNotice({ tone: 'bad', text: 'Select a PDF policy file first.' });
      return;
    }
    setNotice(null);
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      if (name.trim()) fd.append('name', name.trim());
      const res = await api<PolicyItem & { is_duplicate?: boolean; parsing?: boolean }>(
        '/api/admin/policies',
        { method: 'POST', body: fd },
      );
      setName('');
      setFile(null);
      if (fileRef.current) fileRef.current.value = '';
      if (res.parsing) {
        setEvents([]);
        setStreamingSha(res.sha256);
        setNotice({
          tone: 'ok',
          text: `Uploaded ${res.name} (v${res.version}, ${res.short_sha}) — parsing started.`,
        });
      } else {
        setNotice({
          tone: 'ok',
          text: res.is_duplicate
            ? `Exact content already stored (${res.short_sha}, v${res.version}) — reused without rescanning.`
            : `Stored ${res.name} (v${res.version}, ${res.short_sha}).`,
        });
      }
      void qc.invalidateQueries({ queryKey: ['admin-policies'] });
    } catch (err) {
      setNotice({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  };

  const withdraw = async (sha256: string) => {
    setNotice(null);
    setBusySha(sha256);
    try {
      const res = await api<PolicyItem>(
        `/api/admin/policies/${encodeURIComponent(sha256)}/withdraw`,
        { method: 'POST' },
      );
      setNotice({
        tone: 'ok',
        text: `Marked ${res.name} (${res.short_sha}) withdrawn. Stored evidence preserved.`,
      });
      void qc.invalidateQueries({ queryKey: ['admin-policies'] });
    } catch (err) {
      setNotice({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    } finally {
      setBusySha(null);
    }
  };

  const remove = async (sha256: string) => {
    setNotice(null);
    setBusySha(sha256);
    try {
      const res = await api<PolicyItem>(`/api/admin/policies/${encodeURIComponent(sha256)}`, {
        method: 'DELETE',
      });
      setNotice({
        tone: 'ok',
        text: `Withdrew ${res.name} (${res.short_sha}) — bytes retained per audit policy.`,
      });
      void qc.invalidateQueries({ queryKey: ['admin-policies'] });
    } catch (err) {
      setNotice({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    } finally {
      setBusySha(null);
    }
  };

  const policies = (!wait && q.data?.policies) || [];

  return (
    <section
      aria-label="Bank policies"
      className="rounded-card border border-foam bg-white p-4 shadow-1"
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Label>Bank Policies</Label>
          <Mono className="text-xs text-ink-3">{policies.length} stored</Mono>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Policy display name"
            aria-label="Policy display name"
            className="h-8 rounded-chip border border-line bg-white px-3 text-xs text-ink placeholder:text-ink-3 focus:border-black focus:outline-none"
          />
          <input
            ref={fileRef}
            type="file"
            accept="application/pdf,.pdf"
            aria-label="Policy PDF file"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="text-xs text-ink-2 file:mr-2 file:rounded-chip file:border file:border-line file:bg-mist file:px-2.5 file:py-1 file:text-xs file:font-medium file:text-ink"
          />
          <Btn kind="primary" size="sm" busy={busy} onClick={() => void upload()}>
            <FileUp className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden />
            <span>Upload policy</span>
          </Btn>
        </div>
      </div>

      {notice && (
        <div
          role="alert"
          className={`mb-3 flex items-center gap-2 rounded-card border px-3 py-2 text-xs ${
            notice.tone === 'ok'
              ? 'border-ok-border bg-ok-bg text-ok-ink'
              : 'border-bad-border bg-bad-bg text-bad-ink'
          }`}
        >
          {notice.tone === 'bad' && <ShieldAlert className="h-3.5 w-3.5 shrink-0" />}
          <span>{notice.text}</span>
        </div>
      )}

      {events.length > 0 && (
        <div
          aria-label="Policy parsing stream"
          className="mb-3 max-h-40 overflow-y-auto rounded-card border border-line bg-ivory-light p-3"
        >
          <div className="mb-1.5 flex items-center justify-between">
            <span className="text-[11px] font-medium uppercase tracking-[0.06em] text-ink-2">
              Live policy ingestion
            </span>
            {streamingSha && <Chip s="warn">parsing</Chip>}
          </div>
          <ul className="space-y-1 font-mono text-[11px] text-ink-2">
            {events.map((ev, i) => (
              <li key={i} className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-ink">{ev.stage}</span>
                {ev.page != null && <span className="text-ink-3">p{ev.page}</span>}
                <span className="text-ink-3">{ev.status}</span>
                <span>{ev.detail}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {wait && <Loading wait={wait} label="Loading stored policies" size="small" />}
      {!wait && q.isError && (
        <p className="text-xs text-bad-ink">Could not load stored policies.</p>
      )}
      {!wait && !q.isError && policies.length === 0 && (
        <p className="text-xs italic text-ink-3">
          No bank policy uploaded yet. Upload a PDF above so new runs compare against a stored
          versioned policy.
        </p>
      )}

      {policies.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead className="border-b border-line text-[11px] uppercase tracking-[0.05em] text-ink-3">
              <tr>
                <th className="py-2 pr-3 font-medium">Policy</th>
                <th className="py-2 pr-3 font-medium">Version</th>
                <th className="py-2 pr-3 font-medium">Status</th>
                <th className="py-2 pr-3 font-medium">Clauses</th>
                <th className="py-2 pr-3 font-medium">Hash</th>
                <th className="py-2 pr-3 font-medium">Uploaded</th>
                <th className="py-2 pr-3 font-medium">Runs</th>
                <th className="py-2 text-right font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {policies.map((p) => (
                <tr key={p.sha256} className="border-t border-hair align-middle">
                  <td className="py-2.5 pr-3">
                    <div className="font-medium text-ink">{p.name}</div>
                    <Mono className="text-[11px] text-ink-3">{p.filename}</Mono>
                    {p.error && (
                      <div className="mt-0.5 text-[11px] text-bad-ink">Parse error: {p.error}</div>
                    )}
                  </td>
                  <td className="py-2.5 pr-3">
                    <Mono>v{p.version}</Mono>
                  </td>
                  <td className="py-2.5 pr-3">
                    <Chip
                      s={
                        p.status === 'active'
                          ? 'ok'
                          : p.status === 'withdrawn'
                            ? 'bad'
                            : 'idle'
                      }
                    >
                      {p.status === 'superseded' ? 'not active' : p.status}
                    </Chip>
                  </td>
                  <td className="py-2.5 pr-3">
                    {p.clause_count != null ? (
                      <Mono>{p.clause_count}</Mono>
                    ) : (
                      <span className="italic text-ink-3">not parsed</span>
                    )}
                  </td>
                  <td className="py-2.5 pr-3">
                    <Mono title={p.sha256}>{p.short_sha}</Mono>
                  </td>
                  <td className="py-2.5 pr-3 text-ink-2">
                    <div>{p.uploaded_at.slice(0, 19).replace('T', ' ')} UTC</div>
                    <div className="text-[11px] text-ink-3">{p.uploaded_by}</div>
                  </td>
                  <td className="py-2.5 pr-3">
                    <Mono>{p.used_by_runs.length}</Mono>
                  </td>
                  <td className="py-2.5 text-right">
                    <div className="flex justify-end gap-1.5">
                      {p.status !== 'withdrawn' && (
                        <HoldButton
                          disabled={busySha === p.sha256}
                          onConfirm={() => void withdraw(p.sha256)}
                        >
                          Withdraw
                        </HoldButton>
                      )}
                      <Btn
                        size="sm"
                        disabled={busySha === p.sha256}
                        onClick={() => void remove(p.sha256)}
                      >
                        Delete
                      </Btn>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
