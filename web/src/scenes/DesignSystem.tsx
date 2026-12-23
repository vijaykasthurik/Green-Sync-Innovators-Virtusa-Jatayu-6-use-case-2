import { useState } from 'react';
import {
  Btn,
  Chip,
  EvidenceCard,
  HoldButton,
  Label,
  Mono,
  NOT_REPORTED,
  StageTrack,
  ThreeWayCompare,
  type ComparisonStatus,
} from '@/ui/kit';

const CORE_SWATCHES = [
  { name: '--ivory-light', hex: '#FAFAF7', role: 'App background', contrast: '#000000 = 20.08:1' },
  { name: '--ivory-medium', hex: '#F0F0EB', role: 'Cards, panels', contrast: '#000000 = 18.37:1' },
  { name: '--ivory-dark', hex: '#E5E4DF', role: 'Raised panels, headers', contrast: '#000000 = 16.49:1' },
  { name: '--yellow', hex: '#EBDBBC', role: 'Single action colour', contrast: '#000000 = 15.39:1' },
  { name: '--foam', hex: '#BFBFBA', role: 'Hairlines, muted on dark', contrast: 'on #0A0A0A = 10.73:1' },
  { name: '--white', hex: '#FFFFFF', role: 'Evidence quote paper', contrast: '#000000 = 21.00:1' },
  { name: '--black', hex: '#000000', role: 'Text, navigation', contrast: '#FFFFFF = 21.00:1' },
];

const INK_SWATCHES = [
  { name: '--ink-900', hex: '#0A0A0A', contrast: '#FAFAF7 = 18.93:1' },
  { name: '--ink-800', hex: '#141413', contrast: '#FAFAF7 = 17.63:1' },
  { name: '--ink-700', hex: '#1F1F1D', contrast: '#FAFAF7 = 15.79:1' },
  { name: '--ink-600', hex: '#2E2E2B', contrast: 'border / hover' },
  { name: '--ink-500', hex: '#4A4A45', contrast: 'non-text divider (2.22:1)' },
];

const STATUS_SWATCHES = [
  { name: 'compliant', bg: '#D7E8DA', fg: '#1E3B25', ratio: '9.63:1' },
  { name: 'pending', bg: '#F5E9C8', fg: '#4A3B16', ratio: '9.01:1' },
  { name: 'assessing', bg: '#E5E4DF', fg: '#3A3A36', ratio: '8.97:1' },
  { name: 'action', bg: '#F8D7D7', fg: '#4A1C1C', ratio: '10.65:1' },
];

const ALL_STATUSES: ComparisonStatus[] = [
  'compared',
  'not_compared_missing_circular',
  'not_compared_missing_policy',
  'not_compared_missing_rule',
  'not_compared_missing_both',
  'skipped',
];

export default function DesignSystem() {
  const [stage, setStage] = useState(5);
  const [confirmed, setConfirmed] = useState<string>('none yet');

  return (
    <div className="mx-auto max-w-[1280px] space-y-12 px-6 py-10">
      <header className="border-b border-foam pb-6">
        <Label>VINCARA OS · Design System</Label>
        <h1 className="mt-2 font-display text-display font-medium text-black">Instrument specification</h1>
        <p className="mt-2 max-w-[68ch] text-base text-ink-2">
          90% neutral ivory surfaces, 1px foam hairlines, one action colour (<Mono>#EBDBBC</Mono>),
          neutral status pills with 8px dots, and self-hosted Cabinet Grotesk, Switzer, and JetBrains Mono.
        </p>
      </header>

      {/* Core palette */}
      <section className="space-y-4">
        <Label>Core Palette</Label>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4 lg:grid-cols-7">
          {CORE_SWATCHES.map((sw) => (
            <div key={sw.name} className="overflow-hidden rounded-card border border-foam bg-white">
              <div className="h-20 border-b border-foam" style={{ background: sw.hex }} />
              <div className="space-y-1 p-3">
                <div className="mono text-xs font-medium text-black">{sw.name}</div>
                <div className="mono text-xs text-ink-2">{sw.hex}</div>
                <div className="text-[11px] text-ink-3">{sw.role}</div>
                <div className="mono text-[10px] text-ink-3">{sw.contrast}</div>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Dark ink scale */}
      <section className="on-dark dark-grain overflow-hidden rounded-panel bg-ink-900 p-6 text-ivory-light">
        <div className="label !text-foam">Dark Ink Scale (Live View · Intro · Top Bar)</div>
        <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-5">
          {INK_SWATCHES.map((sw) => (
            <div key={sw.name} className="overflow-hidden rounded-card border border-ink-500">
              <div className="h-16" style={{ background: sw.hex }} />
              <div className="space-y-0.5 bg-ink-800 p-3">
                <div className="mono text-xs text-ivory-light">{sw.name}</div>
                <div className="mono text-xs text-foam">{sw.hex}</div>
                <div className="mono text-[10px] text-foam">{sw.contrast}</div>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Status pairs */}
      <section className="space-y-4">
        <Label>Status Pairs &amp; Neutral Pills</Label>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {STATUS_SWATCHES.map((sw) => (
            <div key={sw.name} className="rounded-card border border-foam bg-white p-4">
              <div className="flex items-center justify-between">
                <span className="label">{sw.name}</span>
                <span className="mono text-[11px] text-ink-3">{sw.ratio}</span>
              </div>
              <div className="mt-3 flex gap-2">
                <span className="inline-flex h-7 items-center rounded-sm px-2.5 text-xs font-medium" style={{ background: sw.bg, color: sw.fg }}>
                  {sw.bg}
                </span>
                <span className="mono self-center text-xs text-ink-2">fg {sw.fg}</span>
              </div>
            </div>
          ))}
        </div>
        <div className="flex flex-wrap gap-2">
          <Chip s="ok">VERIFIED</Chip>
          <Chip s="warn">PENDING</Chip>
          <Chip s="idle" dashed>not_compared</Chip>
          <Chip s="info">ASSESSING</Chip>
          <Chip s="bad">ACTION REQUIRED</Chip>
          <Chip s="live">RUNNING</Chip>
        </div>
      </section>

      {/* Typography */}
      <section className="space-y-4 rounded-card border border-foam bg-white p-6">
        <Label>Type Scale (Self-Hosted)</Label>
        <div className="space-y-3 divide-y divide-foam/60">
          <div className="pt-2"><span className="label mr-4">--t-display · 56px</span><span className="font-display text-display">Circular in. Verified rule out.</span></div>
          <div className="pt-2"><span className="label mr-4">--t-h1 · 40px</span><span className="font-display text-3xl">Rollout Dashboard</span></div>
          <div className="pt-2"><span className="label mr-4">--t-h2 · 30px</span><span className="font-display text-2xl">Pending Rulebook Updates</span></div>
          <div className="pt-2"><span className="label mr-4">--t-h3 · 23px</span><span className="font-display text-xl">Collateral Requirement</span></div>
          <div className="pt-2"><span className="label mr-4">--t-body · 15px</span><span className="text-base">Plain code verifies every extracted claim before a person authorises it.</span></div>
          <div className="pt-2"><span className="label mr-4">--t-num · mono</span><span className="mono text-[15px]">₹25,00,000 · 45,000 rows · {NOT_REPORTED}</span></div>
        </div>
      </section>

      {/* Buttons & HoldButton */}
      <section className="space-y-4 rounded-card border border-foam bg-white p-6">
        <Label>Buttons &amp; Press-and-Hold</Label>
        <div className="flex flex-wrap items-center gap-3">
          <Btn kind="primary">Authorise</Btn>
          <Btn kind="solid">Compare</Btn>
          <Btn kind="ghost">Dismiss</Btn>
          <Btn kind="danger">Halt</Btn>
          <Btn kind="primary" disabled>Disabled</Btn>
          <HoldButton onConfirm={() => setConfirmed('rejected')}>Reject</HoldButton>
          <HoldButton armed onConfirm={() => setConfirmed('rolled back')}>Roll back</HoldButton>
        </div>
        <p className="text-xs text-ink-2">Last hold confirm: <Mono>{confirmed}</Mono> (press and hold mouse or Space for 700ms).</p>
      </section>

      {/* StageTrack */}
      <section className="space-y-4 rounded-card border border-foam bg-white p-6">
        <Label>StageTrack (Animated Single Connected Track)</Label>
        <StageTrack
          currentStage={stage}
          onSelectStage={setStage}
          stages={[
            { stage: 5, userCount: 1 },
            { stage: 25, userCount: 2 },
            { stage: 50, userCount: 3, blockedBy: 'open_critical_issue: ISS-0007' },
            { stage: 100, userCount: 5, blockedBy: 'stage_50_window_incomplete' },
          ]}
        />
        <p className="text-xs text-ink-2">Current stage: <Mono>{stage}%</Mono>. Hover 50% or 100% to see the 409 gate tooltip.</p>
      </section>

      {/* EvidenceCard */}
      <section className="space-y-4">
        <Label>EvidenceCard</Label>
        <EvidenceCard
          obligationId="OBL-0117"
          title="MSE borrowers — collateral-free limit"
          valueLabel="₹25,00,000"
          quote="Banks shall extend collateral-free loans up to Rs. 25 lakh to all units in the Micro and Small Enterprises (MSE) sector."
          sourceRef="RBI/2026-27/118"
          page={4}
          charStart={1203}
          charEnd={1298}
        />
      </section>

      {/* ThreeWayCompare — all 6 real statuses */}
      <section className="space-y-4">
        <Label>ThreeWayCompare (All 6 Real ComparisonStatus Values)</Label>
        <ThreeWayCompare
          circularValue="collateral_free <= ₹25,00,000"
          circularSource="RBI/2026-27/118 · p.4"
          policyValue="collateral_free <= ₹25,00,000"
          policySource="MSME-POLICY · para 9(a)"
          ruleValue="facility_amount > ₹5,00,000"
          ruleSource="RULE-MSE-COLLATERAL-01 v7"
          circularVsPolicyStatus="compared"
          policyVsRuleStatus="compared"
          policyVsRuleDiffers
        />
        <div className="space-y-3">
          {ALL_STATUSES.map((st) => (
            <ThreeWayCompare
              key={st}
              circularValue="collateral_free <= ₹25,00,000"
              policyValue={st.includes('policy') || st.includes('both') ? null : 'collateral_free <= ₹25,00,000'}
              ruleValue={st.includes('rule') || st.includes('both') ? null : 'collateral_free <= ₹25,00,000'}
              circularVsPolicyStatus={st}
              policyVsRuleStatus={st}
            />
          ))}
        </div>
      </section>
    </div>
  );
}
