import { useState } from 'react';
import { useAuth } from '@/auth/AuthContext';
import { useAdminDashboard } from '@/scenes/DemoDashboard';
import { IssueReportForm } from '@/scenes/issues';
import { UsersPage, type DemoUserView } from './index';

export default function UsersRoute() {
  const [selectedUser, setSelectedUser] = useState<DemoUserView | null>(null);
  const { can } = useAuth();
  const dashboard = useAdminDashboard();
  const ruleId = dashboard.data?.rollout.value?.rule_id ?? null;
  const rolloutStage = dashboard.data?.rollout.value?.stage ?? null;

  return (
    <div className="min-h-screen bg-ivory-light">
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
        <UsersPage ruleId={ruleId} rolloutStage={rolloutStage} onReportIssue={can('report_issue') ? setSelectedUser : undefined} />
      )}
    </div>
  );
}
