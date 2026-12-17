"use client";

import Link from "next/link";
import { useSession } from "@/hooks/useSession";
import { NavLink } from "./NavLink";

export function Sidebar() {
  const { user, status, logout } = useSession();

  return (
    <aside className="hidden w-sidebar shrink-0 flex-col gap-8 border-r border-line bg-surface p-5 pb-[calc(var(--player-height)+1.25rem)] md:flex">
      <Link href="/" className="flex items-center gap-2.5 px-2 font-display text-xl font-bold tracking-tight">
        <span aria-hidden="true" className="grid h-8 w-8 place-items-center rounded-full bg-accent">
          <span className="h-3 w-3 rounded-full bg-canvas" />
        </span>
        Sonara
      </Link>
      <nav aria-label="Primary" className="flex flex-col gap-1">
        <NavLink href="/">Home</NavLink>
        <NavLink href="/search">Search</NavLink>
        <NavLink href="/playlists">Your playlists</NavLink>
        {status === "authenticated" && user && (user.role === "artist" || user.role === "admin") ? (
          <NavLink href="/studio">Artist studio</NavLink>
        ) : null}
      </nav>
      <div className="mt-auto flex flex-col gap-1 text-sm">
        {status === "authenticated" && user ? (
          <>
            <div className="truncate px-3 py-1.5 font-medium text-content" data-testid="sidebar-user">
              {user.display_name}
            </div>
            <button
              type="button"
              onClick={() => void logout()}
              className="rounded-control px-3 py-2 text-left text-muted hover:bg-raised hover:text-content"
            >
              Log out
            </button>
          </>
        ) : (
          <>
            <Link href="/login" className="rounded-control px-3 py-2 text-muted hover:bg-raised hover:text-content">
              Log in
            </Link>
            <Link href="/register" className="rounded-control px-3 py-2 text-muted hover:bg-raised hover:text-content">
              Create account
            </Link>
          </>
        )}
      </div>
    </aside>
  );
}
