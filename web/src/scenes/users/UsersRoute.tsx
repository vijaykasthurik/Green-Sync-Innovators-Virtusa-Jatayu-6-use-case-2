import { useState } from 'react';
import { IssueReportForm } from '@/scenes/issues';
import { UsersPage, type DemoUserView } from './index';

export default function UsersRoute() {
  const [selectedUser, setSelectedUser] = useState<DemoUserView | null>(null);

  return (
    <div className="min-h-screen bg-ivory-light">
      {selectedUser && selectedUser.decision ? (
        <div className="mx-auto max-w-2xl p-6">
          <IssueReportForm
            userId={selectedUser.userId}
            userName={selectedUser.name}
            ruleId={selectedUser.decision.rule_id}
            ruleVersion={selectedUser.decision.rule_version}
            stage={selectedUser.currentStage}
            onCancel={() => setSelectedUser(null)}
          />
        </div>
      ) : (
        <UsersPage onReportIssue={setSelectedUser} />
      )}
    </div>
  );
}
