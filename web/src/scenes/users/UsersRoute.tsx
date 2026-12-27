import { useState } from 'react';
import { useAuth } from '@/auth/AuthContext';
import { useAdminDashboard } from '@/scenes/DemoDashboard';
import { IssueReportForm } from '@/scenes/issues';
import { Scene } from '@/shell/Shell';
import { AccountsPanel } from './AccountsPanel';
import { UsersPage, type DemoUserView } from './index';

export default function UsersRoute() {
  const [selectedUser, setSelectedUser] = useState<DemoUserView | null>(null);
  const { can } = useAuth();
  const dashboard = useAdminDashboard();
  const ruleId = dashboard.data?.rollout.value?.rule_id ?? null;
  const rolloutStage = dashboard.data?.rollout.value?.stage ?? null;

  // Cohorts are drawn from the demonstration borrowers, so no staff account is ever in one.
  const cohort = dashboard.isError
    ? 'not known'
    : dashboard.isLoading
      ? 'loading…'
      : rolloutStage === null
        ? 'no rollout'
        : 'not a borrower account';

  return (
    <Scene>
      {selectedUser && selectedUser.decision ? (
        <div className="mx-auto max-w-2xl p-6">
          <IssueReportForm
            userId={selectedUser.userId}
            userName={selectedUser.name}
            ruleId={selectedUser.decision.rule_id}
            ruleVersion={selectedUser.decision.rule_version}
            stage={rolloutStage ?? selectedUser.currentStage}
            onCancel={() => setSelectedUser(null)}
          />
        </div>
      ) : (
        <div className="mx-auto max-w-[1320px] space-y-10">
          <header>
            <div className="text-[11px] font-medium uppercase tracking-[0.08em] text-[#6C747C]">Admin</div>
            <h1 className="mt-1 font-display text-[30px] font-medium leading-tight text-[#1F2E4A]">Users</h1>
            <p className="mt-1 text-sm text-[#343A40]">Everyone who can sign in, and the borrowers a rollout reaches.</p>
          </header>
          <AccountsPanel cohort={cohort} />
          {rolloutStage !== null && (
            <UsersPage ruleId={ruleId} rolloutStage={rolloutStage} onReportIssue={can('report_issue') ? setSelectedUser : undefined} />
          )}
        </div>
      )}
    </Scene>
  );
}
