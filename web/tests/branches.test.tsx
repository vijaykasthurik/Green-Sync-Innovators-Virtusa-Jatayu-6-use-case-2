import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, it } from 'vitest';
import type { RulePath } from '@/api/types';
import { Branches, BRANCH_STATE, type BranchNode, type BranchState } from '@/ui/Branches';
import { RulePathBranches } from '@/ui/branchViews';

const states = Object.keys(BRANCH_STATE) as BranchState[];

it('never draws two states the same way: each has its own word and its own mark', () => {
  const nodes = states.map((state, col): BranchNode => ({ id: state, label: `Step ${col}`, state, col, row: 0 }));
  render(<Branches label="All states" nodes={nodes} edges={[]} />);
  const drawn = states.map((s) => document.querySelector(`[data-branch-node="${s}"]`));
  const words = drawn.map((n) => n?.querySelector('span span:last-child')?.textContent);
  expect(new Set(words).size).toBe(states.length);
  expect(new Set(drawn.map((n) => n?.querySelector('svg')?.innerHTML)).size).toBe(states.length);
});

it('dashes a branch nothing has passed along, and marks where two answers part', () => {
  const node = (id: string, state: BranchState, col: number): BranchNode => ({ id, label: id, state, col, row: 0 });
  render(
    <Branches
      label="Edges"
      nodes={[node('a', 'done', 0), node('b', 'differs', 1), node('c', 'waiting', 2)]}
      edges={[{ from: 'a', to: 'b' }, { from: 'b', to: 'c' }]}
    />,
  );
  const [ab, bc] = ['a-b', 'b-c'].map((e) => document.querySelector(`[data-branch-edge="${e}"]`));
  expect(ab).not.toHaveAttribute('stroke-dasharray');
  expect(bc).toHaveAttribute('stroke-dasharray');
  expect(ab?.getAttribute('stroke')).not.toBe(bc?.getAttribute('stroke'));
});

it('keeps the detail out of the way until a node is opened', () => {
  render(
    <Branches
      label="Detail"
      nodes={[{ id: 'a', label: 'Reader', state: 'done', col: 0, row: 0, detail: 'What it wrote' }, { id: 'b', label: 'Later', state: 'waiting', col: 1, row: 0 }]}
      edges={[{ from: 'a', to: 'b' }]}
    />,
  );
  expect(screen.queryByText('What it wrote')).toBeNull();
  const reader = screen.getByRole('button', { name: /Reader/ });
  fireEvent.click(reader);
  expect(reader).toHaveAttribute('aria-expanded', 'true');
  expect(screen.getByText('What it wrote')).toBeInTheDocument();
  // There is nothing to open on a step that has produced nothing.
  expect(screen.queryByRole('button', { name: /Later/ })).toBeNull();
});

it('a rule path shows where the version stands and tells "not run" from "not recorded"', () => {
  const step = (key: string, state: string, note: string | null = null) => ({ key, state, note, at: null, by: null });
  const path = {
    rule_id: 'R-1', version: 9, status: 'draft', subject: null, share: null, created_at: '2026-01-01T00:00:00Z', created_by: 'Asha', created_by_me: false,
    current: 'backtest',
    steps: [step('draft', 'done'), step('backtest', 'refused', 'no evaluator for this rule'), step('compliance', 'not_run'), step('risk', 'not_recorded'), step('it', 'not_run'), step('shadow', 'not_run'), step('stage-5', 'not_run'), step('rollback', 'not_run')],
  } as unknown as RulePath;
  render(<RulePathBranches path={path} />);
  const group = screen.getByRole('group', { name: 'The path of R-1 version 9' });
  expect(group.querySelector('[aria-current="step"]')).toHaveAttribute('data-branch-node', 'backtest');
  expect(group.querySelector('[data-branch-node="backtest"]')).toHaveAttribute('data-state', 'failed');
  expect(group.querySelector('[data-branch-node="compliance"]')).toHaveAttribute('data-state', 'waiting');
  expect(group.querySelector('[data-branch-node="risk"]')).toHaveAttribute('data-state', 'not-recorded');
  fireEvent.click(within(group).getByRole('button', { name: /Backtest/ }));
  expect(screen.getByText('no evaluator for this rule')).toBeInTheDocument();
});
