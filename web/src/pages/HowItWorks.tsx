import { Bot, Code2, UserCheck } from 'lucide-react';
import { Card, PageHeader, Pill } from '@/components/ui';
import { ROLES } from '@/lib/vocab';

const STATUSES: { pill: React.ReactNode; text: string }[] = [
  { pill: <Pill tone="success">Confirmed</Pill>, text: 'Both readers listed the requirement the same way and the wording was found word for word in the circular.' },
  { pill: <Pill tone="review">Needs your review</Pill>, text: 'The readers disagreed. A second opinion was given, but a person decides. These items are always shown.' },
  { pill: <Pill tone="danger">Set aside</Pill>, text: 'A reader quoted text that could not be found in the circular, or gave an answer that could not be checked. It is not used — but it stays visible.' },
  { pill: <Pill tone="success">No differences</Pill>, text: 'The comparison was made and nothing differs.' },
  { pill: <Pill tone="neutral" dashed>Not checked</Pill>, text: 'The comparison could not be made (for example, no matching system rule). It says nothing about differences.' },
  { pill: <Pill tone="danger">Differences</Pill>, text: 'The policy or system rule does not yet reflect the circular, or they do not match each other.' },
  { pill: <Pill tone="review">Needs your approval</Pill>, text: 'A suggested change. Nothing changes until a person approves it, and the rule itself is updated through the bank’s change process.' },
];

const FLAGS = [
  ['Both readers use the same kind of AI — agreement is weaker evidence', 'When both readers are the same kind of AI, their agreement shows consistency, not independent confirmation. Review important items yourself.'],
  ['Scanned page — please double-check', 'The page was an image and was read with OCR. Reading quality was lower than usual, so compare the quote with the page.'],
  ['Bank policy not included', 'The policy comparison could not run (for example, its service was not running). Policy comparisons show “Not checked”.'],
  ['The AI service was busy', 'Some requests had to be retried. Results are complete; the check just took longer.'],
];

export default function HowItWorks() {
  return (
    <div className="space-y-8">
      <PageHeader title="How it works" subtitle="AI reads, code checks, people approve." />
      <div className="grid gap-4 md:grid-cols-3">
        {[
          { icon: Bot, t: 'AI reads', d: 'Two separate readers list every requirement in the circular with its exact wording. Where they disagree, an Advocate, a Challenger and a Judge give a second opinion.' },
          { icon: Code2, t: 'Code checks', d: 'Plain code confirms every quote exists in the circular, reads every number twice, and compares each requirement with your policy and system rule.' },
          { icon: UserCheck, t: 'People approve', d: 'Nothing changes on its own. Every suggested change waits for an approver — and the person who started a check cannot approve its changes.' },
        ].map(({ icon: Icon, t, d }) => (
          <Card key={t} className="p-5">
            <Icon className="h-6 w-6 text-accent" aria-hidden />
            <h2 className="mt-3 text-lg font-semibold">{t}</h2>
            <p className="mt-1 text-ink-700">{d}</p>
          </Card>
        ))}
      </div>

      <Card className="overflow-x-auto">
        <h2 className="px-5 pt-5 text-lg font-semibold">Who does what</h2>
        <table className="mt-3 w-full min-w-[600px] text-left">
          <thead className="bg-subtle text-sm text-ink-500">
            <tr><th className="px-5 py-2.5 font-medium">Role</th><th className="px-5 py-2.5 font-medium">What it does</th><th className="px-5 py-2.5 font-medium">Kind</th></tr>
          </thead>
          <tbody>
            {ROLES.map((r) => (
              <tr key={r.key} className="border-t border-line">
                <td className="px-5 py-3 font-medium text-ink-900">{r.name}</td>
                <td className="px-5 py-3 text-ink-700">{r.description}</td>
                <td className="px-5 py-3 text-sm text-ink-500">{r.code ? 'Code, not AI' : 'AI'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <Card className="p-5">
        <h2 className="text-lg font-semibold">What each status means</h2>
        <dl className="mt-3 divide-y divide-line">
          {STATUSES.map((s, i) => (
            <div key={i} className="grid gap-2 py-3 sm:grid-cols-[220px_1fr] sm:items-center">
              <dt>{s.pill}</dt>
              <dd className="text-ink-700">{s.text}</dd>
            </div>
          ))}
        </dl>
      </Card>

      <Card className="p-5">
        <h2 className="text-lg font-semibold">Run-health notes you may see</h2>
        <dl className="mt-3 space-y-3">
          {FLAGS.map(([t, d]) => (
            <div key={t}>
              <dt className="font-medium text-ink-900">{t}</dt>
              <dd className="text-ink-700">{d}</dd>
            </div>
          ))}
        </dl>
      </Card>
    </div>
  );
}
