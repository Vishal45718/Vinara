import type { Metadata } from "next";
import { AlbumDetailView } from "@/components/albums/AlbumDetailView";

export const metadata: Metadata = { title: "Album" };

export default async function AlbumPage({ params }: { params: Promise<{ albumId: string }> }) {
  const { albumId } = await params;
  return <AlbumDetailView albumId={albumId} />;
}
