import type { ReactNode } from "react";

/** An empty screen explains what will appear here and what to do next. */
export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-tile border border-dashed border-line-strong px-6 py-12 text-center">
      <h2 className="font-display text-lg font-semibold">{title}</h2>
      {children ? <p className="mx-auto mt-2 max-w-md text-sm text-muted">{children}</p> : null}
    </div>
  );
}
