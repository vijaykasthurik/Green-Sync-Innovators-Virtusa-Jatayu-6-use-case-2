import { useState } from 'react';
import { PALETTE } from '@/theme/palette';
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

/** Contrast between two colours, as WCAG defines it. Worked out here so it cannot go out of date. */
function ratio(a: string, b: string): string {
  const light = (hex: string) => {
    const [r = 0, g = 0, bl = 0] = [1, 3, 5].map((i) => {
      const c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [x, y] = [light(a), light(b)];
  return `${((Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)).toFixed(2)}:1`;
}

const { ivoryLight, ivoryMedium, ivoryDark, yellow, foam, white, black, pine, ink700, ink500, inkScale } = PALETTE;

const CORE_SWATCHES = [
  { name: 'ivory-light', hex: ivoryLight, role: 'App background', contrast: `text on it ${ratio(black, ivoryLight)}` },
  { name: 'ivory-medium', hex: ivoryMedium, role: 'Quiet panels', contrast: `text on it ${ratio(black, ivoryMedium)}` },
  { name: 'ivory-dark', hex: ivoryDark, role: 'Raised panels', contrast: `text on it ${ratio(black, ivoryDark)}` },
  { name: 'white', hex: white, role: 'Cards', contrast: `text on it ${ratio(black, white)}` },
  { name: 'sand', hex: yellow, role: 'Accent, never a button', contrast: `text on it ${ratio(black, yellow)}` },
  { name: 'pine', hex: pine, role: 'The action, and focus', contrast: `on the background ${ratio(pine, ivoryLight)}` },
  { name: 'ink', hex: black, role: 'Text', contrast: `on the background ${ratio(black, ivoryLight)}` },
  { name: 'ink-2', hex: ink700, role: 'Second text', contrast: `on the background ${ratio(ink700, ivoryLight)}` },
  { name: 'ink-3', hex: ink500, role: 'Quiet text', contrast: `on the background ${ratio(ink500, ivoryLight)}` },
  { name: 'hairline', hex: foam, role: 'Lines, control edges', contrast: `on the background ${ratio(foam, ivoryLight)}` },
];

const INK_SWATCHES = Object.entries(inkScale).map(([step, hex]) => ({ name: `ink-${step}`, hex, contrast: `ivory on it ${ratio(ivoryLight, hex)}` }));

const STATUS_SWATCHES = (['compliant', 'pending', 'assessing', 'action'] as const).map((name) => {
  const { bg, fg } = PALETTE[name];
  return { name, bg, fg, ratio: ratio(fg, bg) };
});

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
          Ivory surfaces and hairlines, one action colour (<Mono>{pine}</Mono>), sand (<Mono>{yellow}</Mono>) for accents only,
          status pills with a dot and a word, and self-hosted Cabinet Grotesk, Switzer, and JetBrains Mono.
        </p>
      </header>

      {/* Core palette */}
      <section className="space-y-4">
        <Label>Core Palette</Label>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4 lg:grid-cols-5">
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
      <section className="on-dark overflow-hidden rounded-panel bg-ink-900 p-6 text-ivory-light">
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
