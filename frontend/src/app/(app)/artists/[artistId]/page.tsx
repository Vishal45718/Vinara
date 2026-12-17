import type { Metadata } from "next";
import { ArtistDetailView } from "@/components/artists/ArtistDetailView";

export const metadata: Metadata = { title: "Artist" };

export default async function ArtistPage({ params }: { params: Promise<{ artistId: string }> }) {
  const { artistId } = await params;
  return <ArtistDetailView artistId={artistId} />;
}
