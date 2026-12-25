import type { ReactNode } from 'react';

/** The plain page background behind every screen. */
export function Background({ children }: { children: ReactNode }) {
  return (
    <>
      <div className="mesh" aria-hidden />
      {children}
    </>
  );
}
