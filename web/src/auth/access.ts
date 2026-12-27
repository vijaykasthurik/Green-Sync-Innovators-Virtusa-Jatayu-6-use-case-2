// What each role is offered on screen. It decides nothing: the API is the only enforcer.
// access.json mirrors the backend. tests/test_api/test_access_mirror.py calls the real API as every
// role; when the two disagree the backend is right and access.json is wrong.
import type { User } from '@/api/types';
import table from './access.json';

export type Role = User['role'];
export type Action = keyof typeof table;

export function rolesFor(action: Action): Role[] {
  return table[action] as Role[];
}

export function roleCan(role: Role, action: Action): boolean {
  return rolesFor(action).includes(role);
}

/** Pages that exist only to do something. Pages that only show things are open to everyone signed in. */
export const AREAS = {
  newAnalysis: {
    path: '/new',
    needs: 'start_run',
    purpose: 'A new circular is uploaded and its analysis is started here.',
  },
  admin: {
    path: '/admin',
    needs: 'move_rollout',
    purpose: 'Rollouts are moved forward and rules are rolled back here.',
  },
  sign: {
    path: '/sign',
    needs: 'sign_gate2',
    purpose: 'Gate 2 compliance, risk, and IT sign-offs are recorded here.',
  },
  drafts: {
    path: '/drafts',
    needs: 'draft_rule',
    purpose: 'Rule drafts are created from accepted changes and backtested here.',
  },
  users: {
    path: '/users',
    needs: 'move_rollout',
    purpose: 'Rollout cohort accounts and reported issues are managed here.',
  },
} as const satisfies Record<string, { path: string; needs: Action; purpose: string }>;

export type AreaName = keyof typeof AREAS;

/** What each role's own start page is called. */
export const HOME_NAME: Record<Role, string> = {
  viewer: 'Overview',
  compliance: 'Compliance sign-off',
  risk: 'Risk sign-off',
  it: 'IT sign-off',
  analyst: 'Command Center',
  approver: 'Approvals',
  admin: 'Admin',
};

const PLURAL: Record<Role, string> = {
  viewer: 'viewers',
  compliance: 'compliance signers',
  risk: 'risk signers',
  it: 'IT signers',
  analyst: 'analysts',
  approver: 'approvers',
  admin: 'admins',
};

/** "admins", or "analysts, approvers and admins". */
export function whoCan(action: Action): string {
  const names = rolesFor(action).map((r) => PLURAL[r]);
  return names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names.join('');
}
