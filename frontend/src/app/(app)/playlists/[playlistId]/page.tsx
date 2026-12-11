import { EmptyState } from "@/components/ui/EmptyState";
import { PageHeader } from "@/components/ui/PageHeader";

export default async function PlaylistPage({ params }: { params: Promise<{ playlistId: string }> }) {
  const { playlistId } = await params;
  return (
    <>
      <PageHeader title="Playlist">{`ID ${playlistId}`}</PageHeader>
      <EmptyState title="Playlist details are not connected yet">Tracks will be listed here.</EmptyState>
    </>
  );
}
