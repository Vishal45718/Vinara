import type { Metadata } from "next";
import { PlaylistDetailView } from "@/components/playlists/PlaylistDetailView";

export const metadata: Metadata = { title: "Playlist" };

export default async function PlaylistPage({ params }: { params: Promise<{ playlistId: string }> }) {
  const { playlistId } = await params;
  return <PlaylistDetailView playlistId={playlistId} />;
}
