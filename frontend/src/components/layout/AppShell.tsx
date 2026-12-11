import type { ReactNode } from "react";
import { PlayerBar } from "./PlayerBar";
import { Sidebar } from "./Sidebar";

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <main className="min-w-0 flex-1 px-5 pb-[calc(var(--player-height)+2rem)] pt-8 md:px-10">{children}</main>
      <PlayerBar />
    </div>
  );
}
