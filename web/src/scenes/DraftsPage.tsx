import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { api, isApiError } from '@/api/client';
import { useRulePaths, useRules } from '@/api/queries';
import { useGate2Waiting } from '@/scenes/SignGate2Page';
import { Scene } from '@/shell/Shell';
import { RulePathBranches } from '@/ui/branchViews';
import { Btn, Chip, Label, Loading, Mono, useWait } from '@/ui/kit';

export default function DraftsPage() {
  const qc = useQueryClient();
  const waiting = useGate2Waiting();
  const wait = useWait(waiting.isLoading);
  const rules = useRules();
  const paths = useRulePaths();
  const [ruleId, setRuleId] = useState('');
  const [version, setVersion] = useState('');
  const [parentVersion, setParentVersion] = useState('');
  const [dsl, setDsl] = useState('');
  const [changeIntent, setChangeIntent] = useState('');
  const [sourceCircular, setSourceCircular] = useState('');
  const [sourceQuote, setSourceQuote] = useState('');
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ tone: 'ok' | 'bad'; text: string } | null>(null);

  const known = rules.data?.items.find((r) => r.rule_id === ruleId.trim());

  const createDraft = async () => {
    setNotice(null);
    if (!ruleId.trim() || !version.trim() || !dsl.trim()) {
      setNotice({ tone: 'bad', text: 'Rule ID, version number, and DSL are required.' });
      return;
    }
    setBusyKey('create');
    try {
      await api(`/api/rules/${encodeURIComponent(ruleId.trim())}/versions`, {
        method: 'POST',
        json: {
          version: Number(version),
          dsl: dsl.trim(),
          parent_version: parentVersion.trim() ? Number(parentVersion) : null,
          change_intent: changeIntent.trim() || null,
          source_circular: sourceCircular.trim() || null,
          source_quote: sourceQuote.trim() || null,
        },
      });
      setNotice({ tone: 'ok', text: `Created draft ${ruleId.trim()} v${version.trim()}.` });
      void qc.invalidateQueries({ queryKey: ['rules'] });
      setVersion('');
      setDsl('');
      setChangeIntent('');
      void qc.invalidateQueries({ queryKey: ['gate2-waiting'] });
      void qc.invalidateQueries({ queryKey: ['overview'] });
    } catch (err) {
      setNotice({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    } finally {
      setBusyKey(null);
    }
  };

  const runBacktest = async (rid: string, ver: number) => {
    setNotice(null);
    const key = `${rid}:${ver}`;
    setBusyKey(key);
    try {
      await api(`/api/backtest/${encodeURIComponent(rid)}/${ver}`, { method: 'POST' });
      setNotice({ tone: 'ok', text: `Backtest completed for ${rid} v${ver}.` });
      void qc.invalidateQueries({ queryKey: ['gate2-waiting'] });
      void qc.invalidateQueries({ queryKey: ['overview'] });
    } catch (err) {
      setNotice({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    } finally {
      setBusyKey(null);
    }
  };

  const items = (!wait && waiting.data?.items) || [];

  return (
    <Scene>
      <div className="mx-auto max-w-[1160px] space-y-6 px-6 py-6">
        <div>
          <h1 className="font-display text-2xl font-medium tracking-[-0.02em] text-ink">
            Rule drafts & backtesting
          </h1>
          <p className="mt-1 text-sm text-ink-2">
            Turn an accepted change intent into a draft rule version and run its historical backtest before Gate 2 signing.
          </p>
        </div>

        {notice && (
          <div
            role="alert"
            className={`rounded-card border px-4 py-2.5 text-sm ${
              notice.tone === 'ok'
                ? 'border-ok-border bg-ok-bg text-ok-ink'
                : 'border-bad-border bg-bad-bg text-bad-ink'
            }`}
          >
            {notice.text}
          </div>
        )}

        <section className="rounded-card border border-line bg-white p-4 space-y-3">
          <Label>Create draft rule version</Label>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <input
              value={ruleId}
              onChange={(e) => setRuleId(e.target.value)}
              placeholder="Rule ID"
              aria-label="Rule ID"
              list="known-rules"
              className="h-9 rounded-chip border border-line px-3 text-xs text-ink"
            />
            <input
              value={version}
              onChange={(e) => setVersion(e.target.value)}
              placeholder="New version (e.g. 9)"
              className="h-9 rounded-chip border border-line px-3 text-xs text-ink"
            />
            <input
              value={parentVersion}
              onChange={(e) => setParentVersion(e.target.value)}
              placeholder="Parent version (optional)"
              className="h-9 rounded-chip border border-line px-3 text-xs text-ink"
            />
          </div>
          <datalist id="known-rules">
            {rules.data?.items.map((r) => <option key={r.rule_id} value={r.rule_id}>{r.subject}</option>)}
          </datalist>
          <p className="text-xs text-ink-3" aria-live="polite">
            {rules.isError
              ? `The list of rules could not be read: ${rules.error.message}`
              : known
                ? `${known.live_version != null ? `v${known.live_version} is live` : 'No version is live'}; the newest is v${known.latest_version} (${known.latest_status}).`
                : rules.data
                  ? `${rules.data.items.length} rules in the store. A new rule ID starts a new rule.`
                  : 'Reading the rules…'}
          </p>
          <input
            value={dsl}
            onChange={(e) => setDsl(e.target.value)}
            placeholder="IF borrower_class == 'MSE' AND facility_amount > 2000000 THEN require_collateral = TRUE"
            className="h-9 w-full rounded-chip border border-line px-3 font-mono text-xs text-ink"
          />
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <input
              value={changeIntent}
              onChange={(e) => setChangeIntent(e.target.value)}
              placeholder="Change intent ID (links draft to accepted change)"
              className="h-9 rounded-chip border border-line px-3 text-xs text-ink"
            />
            <input
              value={sourceCircular}
              onChange={(e) => setSourceCircular(e.target.value)}
              placeholder="Source circular ID"
              className="h-9 rounded-chip border border-line px-3 text-xs text-ink"
            />
          </div>
          <textarea
            value={sourceQuote}
            onChange={(e) => setSourceQuote(e.target.value)}
            placeholder="Exact circular quote backing this draft"
            rows={2}
            className="w-full rounded-chip border border-line px-3 py-2 text-xs text-ink"
          />
          <Btn kind="primary" busy={busyKey === 'create'} onClick={() => void createDraft()}>
            Create draft
          </Btn>
        </section>

        <section className="space-y-3">
          <Label>Draft & shadow versions awaiting Gate 2 ({items.length})</Label>
          {wait && <Loading wait={wait} label="Loading drafts" size="small" />}
          {!wait && items.length === 0 && (
            <div className="rounded-card border border-line bg-white p-4 text-sm text-ink-3">
              No open drafts right now.
            </div>
          )}
          {items.map((it) => {
            const key = `${it.rule_id}:${it.version}`;
            const path = paths.data?.items?.find((x) => x.rule_id === it.rule_id && x.version === it.version);
            const rejection = it.gate2.signatures?.find((s) => s.decision === 'reject');
            return (
              <div key={key} className="rounded-card border border-line bg-white p-5">
                <div className="flex flex-wrap items-center justify-between gap-4">
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <Mono className="text-sm font-medium text-ink">
                      {it.rule_id} v{it.version}
                    </Mono>
                    <Chip s="idle">{it.status}</Chip>
                    {it.gate2.status === 'rejected' && <Chip s="bad">rejected</Chip>}
                    <Chip s={it.has_backtest ? 'ok' : 'warn'}>
                      {it.has_backtest ? 'backtest done' : it.backtest_refused ? 'backtest gave no result' : 'backtest not run'}
                    </Chip>
                    {it.change_intent && <Mono className="text-[11px] text-ink-3">intent: {it.change_intent}</Mono>}
                  </div>
                  <Mono className="block truncate text-xs text-ink-2">{it.dsl}</Mono>
                  {rejection && (
                    <p className="text-xs text-bad-ink">
                      Rejected by {rejection.actor_name} ({rejection.leg}): “{rejection.reason || 'no reason recorded'}”
                    </p>
                  )}
                  {it.backtest_refused && <p className="text-xs text-bad-ink">{it.backtest_refused}</p>}
                </div>
                <Btn
                  size="sm"
                  busy={busyKey === key}
                  onClick={() => void runBacktest(it.rule_id, it.version)}
                >
                  Run backtest
                </Btn>
                </div>
                {path && <div className="mt-8"><RulePathBranches path={path} /></div>}
              </div>
            );
          })}
        </section>
      </div>
    </Scene>
  );
}
