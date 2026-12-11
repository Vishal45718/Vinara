import { Cover } from "@/components/ui/Cover";
import { EmptyState } from "@/components/ui/EmptyState";
import { PageHeader } from "@/components/ui/PageHeader";

export default function HomePage() {
  return (
    <>
      <PageHeader title="Good to see you">Your recent listening and new releases will appear here.</PageHeader>
      <section aria-labelledby="new-releases" className="mb-10">
        <h2 id="new-releases" className="mb-4 font-display text-xl font-semibold">
          New releases
        </h2>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
          {Array.from({ length: 5 }, (_, i) => (
            <div key={i} className="rounded-tile bg-surface p-3">
              <Cover />
              <div className="mt-3 h-3 w-3/4 rounded-full bg-raised" />
              <div className="mt-2 h-3 w-1/2 rounded-full bg-raised" />
            </div>
          ))}
        </div>
      </section>
      <EmptyState title="No listening history yet">Play a song and it will show up here.</EmptyState>
    </>
  );
}
