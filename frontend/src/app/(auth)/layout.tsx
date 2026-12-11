import Link from "next/link";
import type { ReactNode } from "react";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <main className="grid min-h-screen place-items-center px-5">
      <div className="w-full max-w-sm">
        <Link href="/" className="mb-8 block text-center font-display text-2xl font-bold tracking-tight">
          Sonara
        </Link>
        <div className="rounded-tile border border-line bg-surface p-6">{children}</div>
      </div>
    </main>
  );
}
