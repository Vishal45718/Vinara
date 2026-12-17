import Link from "next/link";
import { EmptyState } from "@/components/ui/EmptyState";

export function NotFoundState({
  title = "Page not found",
  message = "We couldn't find what you were looking for.",
}: {
  title?: string;
  message?: string;
}) {
  return (
    <section aria-label={title} className="mx-auto max-w-xl py-8">
      <EmptyState title={title}>{message}</EmptyState>
      <div className="mt-6 flex flex-wrap justify-center gap-3">
        <Link
          href="/"
          className="inline-flex h-10 items-center justify-center rounded-control bg-accent px-5 text-sm font-semibold text-on-accent transition-colors hover:bg-accent-strong"
        >
          Back to Home
        </Link>
        <Link
          href="/search"
          className="inline-flex h-10 items-center justify-center rounded-control border border-line bg-raised px-5 text-sm font-semibold text-content transition-colors hover:bg-hover"
        >
          Search catalogue
        </Link>
      </div>
    </section>
  );
}
