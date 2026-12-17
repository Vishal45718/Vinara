import type { ReactNode } from "react";
import { PlayerProvider } from "@/components/player/PlayerProvider";
import { MobileNav } from "./MobileNav";
import { PlayerBar } from "./PlayerBar";
import { Sidebar } from "./Sidebar";

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <PlayerProvider>
      <div className="flex min-h-screen">
        <Sidebar />
        <main className="min-w-0 flex-1 px-5 pb-[calc(var(--player-height)+5rem)] pt-8 md:px-10 md:pb-[calc(var(--player-height)+2rem)]">
          {children}
        </main>
        <MobileNav />
        <PlayerBar />
      </div>
    </PlayerProvider>
  );
}
