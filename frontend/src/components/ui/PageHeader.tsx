import type { ReactNode } from "react";

export function PageHeader({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <header className="mb-8">
      <h1 className="font-display text-3xl font-bold tracking-tight">{title}</h1>
      {children ? <p className="mt-2 max-w-xl text-muted">{children}</p> : null}
    </header>
  );
}
