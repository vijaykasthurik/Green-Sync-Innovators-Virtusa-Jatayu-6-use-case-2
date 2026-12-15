import type { RoleKey, StageKey } from './runState';

export const STAGE_LABEL: Record<StageKey, string> = {
  read: 'Read',
  find: 'Find requirements',
  check: 'Check independently',
  readers: 'Compare readers',
  opinion: 'Second opinion',
  compare: 'Compare circular · policy · rule',
  changes: 'Suggested changes',
};

export const STAGE_HINT: Record<StageKey, string> = {
  read: 'The circular is read page by page. Scanned pages are read with OCR.',
  find: 'The first reader lists every requirement with its exact wording.',
  check: 'A second reader reads the same text without seeing the first answer.',
  readers: 'The two readers’ lists are compared item by item.',
  opinion: 'Where the readers disagree, an Advocate, a Challenger and a Judge weigh in.',
  compare: 'Each requirement is compared with your bank policy and system rule.',
  changes: 'Each difference becomes a suggested change for a person to approve.',
};

export interface RoleInfo {
  key: RoleKey;
  name: string;
  description: string;
  code: boolean;
}

// Work order §5.4C, plus two rows the backend has that the table did not name
// (Applicability check, Change drafter) so every working part is shown honestly.
export const ROLES: RoleInfo[] = [
  { key: 'reader', name: 'Document reader', description: 'Reads the PDF page by page. Uses OCR on scanned pages.', code: true },
  { key: 'first', name: 'First reader', description: 'Lists every requirement with its exact wording.', code: false },
  { key: 'second', name: 'Second reader', description: 'Reads the same text separately, without seeing the first reader’s answer.', code: false },
  { key: 'fact', name: 'Fact checker', description: 'Confirms every quote exists in the circular and every number matches.', code: true },
  { key: 'gap', name: 'Gap finder', description: 'Flags clauses where nothing was read, so nothing is missed.', code: true },
  { key: 'applicability', name: 'Applicability check', description: 'Checks whether each requirement applies to your bank’s profile.', code: true },
  { key: 'advocate', name: 'Advocate', description: 'Argues why a disputed requirement applies.', code: false },
  { key: 'challenger', name: 'Challenger', description: 'Argues why it may not apply.', code: false },
  { key: 'judge', name: 'Judge', description: 'Weighs both sides and decides.', code: false },
  { key: 'compare', name: 'Comparison engine', description: 'Compares the circular with your policy and system rule.', code: true },
  { key: 'drafter', name: 'Change drafter', description: 'Drafts a suggested change for each difference. Never applies it.', code: false },
  { key: 'audit', name: 'Audit recorder', description: 'Seals every step in a tamper-evident record.', code: true },
];

export const REQ_STATUS_TIP: Record<string, string> = {
  confirmed: 'Both readers listed this requirement the same way and the wording was found in the circular.',
  needs_review: 'The two readers did not agree on this requirement, so a person must decide.',
  set_aside: 'A reader’s answer could not be checked against the circular, so it was not used.',
};

export const RUN_STATUS_TONE: Record<string, 'accent' | 'success' | 'danger' | 'neutral' | 'review'> = {
  queued: 'neutral',
  starting: 'accent',
  running: 'accent',
  succeeded: 'success',
  failed: 'danger',
  cancelled: 'neutral',
};
