import { useId, useState } from 'react';
import { api, isApiError } from '@/api/client';
import { Btn, Chip, Failure, HoldButton, Label, Mono } from '@/ui/kit';
import type { IssueReportPayload, IssueReportResponse, IssueSeverity } from './types';

const SEVERITY_OPTIONS: Array<{
  value: IssueSeverity;
  label: string;
  explanation: string;
}> = [
  {
    value: 'low',
    label: 'Low',
    explanation: 'Confusing, but the decision is correct',
  },
  {
    value: 'medium',
    label: 'Medium',
    explanation: 'The decision may be wrong for me',
  },
  {
    value: 'high',
    label: 'High',
    explanation: 'The decision is wrong for me',
  },
  {
    value: 'critical',
    label: 'Critical',
    explanation: 'The decision is wrong and money or compliance is at risk',
  },
];

export interface IssueReportFormProps {
  userId: string;
  userName?: string;
  ruleId: string;
  ruleVersion: number;
  stage: number;
  onSubmitted?: (response: IssueReportResponse) => void;
  onCancel?: () => void;
  submitFn?: (payload: IssueReportPayload) => Promise<IssueReportResponse>;
}

export function IssueReportForm({
  userId,
  userName,
  ruleId,
  ruleVersion,
  stage,
  onSubmitted,
  onCancel,
  submitFn,
}: IssueReportFormProps) {
  const descriptionId = useId();
  const groupName = useId();
  const [severity, setSeverity] = useState<IssueSeverity>('medium');
  const [description, setDescription] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState<IssueReportResponse | null>(null);

  const isCritical = severity === 'critical';
  const canSubmit = description.trim().length > 0 && !submitting;

  async function doSubmit() {
    if (!canSubmit) return;
    setSubmitting(true);
    setErrorMessage(null);
    const payload: IssueReportPayload = {
      user_id: userId,
      rule_id: ruleId,
      rule_version: ruleVersion,
      stage,
      severity,
      description: description.trim(),
    };
    try {
      const res = submitFn
        ? await submitFn(payload)
        : await api<IssueReportResponse>('/api/issues', { json: payload });
      setConfirmed(res);
      onSubmitted?.(res);
    } catch (err) {
      if (isApiError(err)) {
        setErrorMessage(err.message);
      } else if (err instanceof Error && err.message) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage('The server did not accept the report and gave no reason.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  if (confirmed) {
    return (
      <section
        aria-live="polite"
        data-issue-confirmed="true"
        className="space-y-4 rounded-card border border-compliant-fg bg-compliant-bg p-6 text-compliant-fg shadow-1"
      >
        <div className="flex items-center justify-between gap-2">
          <Label className="!text-compliant-fg">Issue recorded</Label>
          <Chip s="ok" mono>
            {confirmed.issue_id}
          </Chip>
        </div>
        <h2 className="font-display text-2xl font-medium text-compliant-fg">
          Reference {confirmed.issue_id}
        </h2>
        <p className="text-sm text-compliant-fg">
          Your report for <Mono>{ruleId}</Mono> <Mono>v{ruleVersion}</Mono> at stage{' '}
          <Mono>{stage}%</Mono> has been sent to the admin queue.
        </p>
        {onCancel && (
          <Btn kind="solid" size="sm" onClick={onCancel}>
            Back to Users Page
          </Btn>
        )}
      </section>
    );
  }

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (!isCritical) {
          void doSubmit();
        }
      }}
      className="space-y-5 rounded-card border border-foam bg-white p-6 shadow-1"
    >
      <header className="space-y-1 border-b border-foam pb-3">
        <Label>Report an issue{userName ? ` · ${userName}` : ''}</Label>
        <h2 className="font-display text-2xl font-medium text-black">
          Tell the admin what went wrong
        </h2>
      </header>

      {/* Prefilled, NOT editable context */}
      <dl className="grid grid-cols-1 gap-3 rounded-sm border border-foam bg-ivory-light p-3 sm:grid-cols-3">
        <div>
          <dt className="label">Rule</dt>
          <dd className="mono mt-0.5 text-sm text-black" data-readonly-rule="true">
            {ruleId}
          </dd>
        </div>
        <div>
          <dt className="label">Version</dt>
          <dd className="mono mt-0.5 text-sm text-black" data-readonly-version="true">
            v{ruleVersion}
          </dd>
        </div>
        <div>
          <dt className="label">Stage</dt>
          <dd className="mono mt-0.5 text-sm text-black" data-readonly-stage="true">
            {stage}%
          </dd>
        </div>
      </dl>

      <div className="space-y-1.5">
        <label htmlFor={descriptionId} className="label block text-black">
          What happened (required)
        </label>
        <textarea
          id={descriptionId}
          required
          rows={4}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="Describe the decision you saw and why it looks wrong."
          className="w-full rounded-sm border border-foam bg-white p-3 text-sm text-black focus-visible:outline-2 focus-visible:outline-black"
        />
      </div>

      <fieldset className="space-y-2">
        <legend className="label text-black">Severity</legend>
        <div className="grid grid-cols-1 gap-2">
          {SEVERITY_OPTIONS.map((opt) => {
            const selected = severity === opt.value;
            return (
              <label
                key={opt.value}
                className={
                  selected
                    ? opt.value === 'critical'
                      ? 'flex cursor-pointer items-start gap-3 rounded-sm border border-action-fg bg-action-bg p-3 text-action-fg'
                      : 'flex cursor-pointer items-start gap-3 rounded-sm border border-black bg-ivory-medium p-3 text-black'
                    : 'flex cursor-pointer items-start gap-3 rounded-sm border border-foam bg-white p-3 text-black hover:bg-ivory-light'
                }
              >
                <input
                  type="radio"
                  name={groupName}
                  value={opt.value}
                  checked={selected}
                  onChange={() => setSeverity(opt.value)}
                  className="mt-1"
                />
                <span className="flex-1">
                  <span className="block text-sm font-medium">{opt.label}</span>
                  <span className="block text-xs opacity-80">{opt.explanation}</span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>

      {errorMessage && (
        <Failure message={errorMessage} />
      )}

      <div className="flex flex-wrap items-center justify-end gap-3 border-t border-foam pt-4">
        {onCancel && (
          <Btn kind="ghost" type="button" onClick={onCancel}>
            Cancel
          </Btn>
        )}
        {isCritical ? (
          <HoldButton
            tone="destructive"
            armed
            disabled={!canSubmit}
            ariaLabel="Hold to submit critical issue report"
            subLabel="Hold to confirm"
            onConfirm={() => void doSubmit()}
          >
            Submit critical issue
          </HoldButton>
        ) : (
          <Btn kind="primary" type="submit" busy={submitting} disabled={!canSubmit}>
            Submit issue
          </Btn>
        )}
      </div>
    </form>
  );
}
