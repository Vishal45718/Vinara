import { Cover } from "@/components/ui/Cover";
import { EmptyState } from "@/components/ui/EmptyState";

export default async function ArtistPage({ params }: { params: Promise<{ artistId: string }> }) {
  const { artistId } = await params;
  return (
    <>
      <header className="mb-10 flex items-end gap-6">
        <Cover rounded="full" className="h-32 w-32 shrink-0 md:h-44 md:w-44" />
        <div>
          <p className="text-sm text-muted">Artist</p>
          <h1 className="font-display text-4xl font-bold tracking-tight md:text-5xl">Artist profile</h1>
          <p className="mt-2 text-sm text-faint">ID {artistId}</p>
        </div>
      </header>
      <EmptyState title="Artist details are not connected yet">Popular songs, albums and a follow button will appear here.</EmptyState>
    </>
  );
}
