"use client";

import { useEffect } from "react";
import * as Sentry from "@sentry/nextjs";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}): React.JSX.Element {
  useEffect(() => {
    if (process.env.NEXT_PUBLIC_ERROR_TRACKING_ENABLED === "true" && process.env.NEXT_PUBLIC_SENTRY_DSN) {
      Sentry.captureException(error);
    }
  }, [error]);

  return (
    <html lang="en">
      <body className="bg-surface text-content">
        <main className="mx-auto flex min-h-screen max-w-xl flex-col items-center justify-center gap-4 p-6 text-center">
          <h1 className="text-2xl font-semibold">Something went wrong</h1>
          <p className="text-muted">The page could not be displayed. Try again.</p>
          <button className="rounded-full bg-accent px-5 py-3 text-on-accent" onClick={reset}>
            Try again
          </button>
        </main>
      </body>
    </html>
  );
}
