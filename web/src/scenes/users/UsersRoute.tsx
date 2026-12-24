import { useState } from 'react';
import { RolloutStrip } from '@/components/RolloutStrip';
import { IssueReportForm } from '@/scenes/issues';
import { UsersPage, type DemoUser } from './index';

export default function UsersRoute() {
  const [selectedUser, setSelectedUser] = useState<DemoUser | null>(null);

  return (
    <div className="min-h-screen bg-ivory-light">
      <RolloutStrip
        initialState={{
          ruleId: 'RULE-MSE-COLLATERAL-01',
          version: 1,
          stage: 0,
          userCount: 0,
          monitorName: 'Rollout monitor',
          monitorState: 'unknown',
        }}
      />

      {selectedUser ? (
        <div className="mx-auto max-w-2xl p-6">
          <IssueReportForm
            userId={selectedUser.userId}
            userName={selectedUser.name}
            ruleId={selectedUser.current.ruleId}
            ruleVersion={selectedUser.current.ruleVersion}
            stage={selectedUser.current.stage}
            onCancel={() => setSelectedUser(null)}
          />
        </div>
      ) : (
        <UsersPage onReportIssue={setSelectedUser} />
      )}
    </div>
  );
}
