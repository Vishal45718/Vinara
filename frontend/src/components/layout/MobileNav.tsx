"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useSession } from "@/hooks/useSession";

const ITEMS = [
  { href: "/", label: "Home" },
  { href: "/search", label: "Search" },
  { href: "/playlists", label: "Playlists" },
];

export function MobileNav() {
  const pathname = usePathname();
  const { user, status } = useSession();
  const items =
    status === "authenticated" && user && (user.role === "artist" || user.role === "admin")
      ? [...ITEMS, { href: "/studio", label: "Studio" }]
      : ITEMS;
  return (
    <nav
      aria-label="Mobile"
      className="fixed inset-x-0 bottom-[var(--player-height)] z-20 flex items-center justify-around border-t border-line bg-surface px-2 py-2 md:hidden"
    >
      {items.map((item) => {
        const active = pathname === item.href;
        return (
          <Link
            key={item.href}
            href={item.href}
            className={`rounded-control px-3 py-1.5 text-xs font-medium transition-colors ${
              active
                ? "bg-raised text-content"
                : "text-muted hover:bg-raised hover:text-content"
            }`}
          >
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}
