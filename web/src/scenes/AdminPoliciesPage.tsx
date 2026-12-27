import { BankPoliciesPanel } from '@/components/BankPoliciesPanel';
import { Scene } from '@/shell/Shell';

export default function AdminPoliciesPage() {
  return (
    <Scene>
      <div className="mx-auto max-w-[1320px] space-y-6">
        <header>
          <div className="text-[11px] font-medium uppercase tracking-[0.08em] text-[#6C747C]">Admin</div>
          <h1 className="mt-1 font-display text-[30px] font-medium leading-tight text-[#1F2E4A]">Bank policies</h1>
          <p className="mt-1 text-sm text-[#343A40]">
            Versioned policy documents, clause counts, content hashes, and run usage.
          </p>
        </header>
        <BankPoliciesPanel />
      </div>
    </Scene>
  );
}
