import type { Metadata } from "next";
import { PlaylistsIndexView } from "@/components/playlists/PlaylistsIndexView";

export const metadata: Metadata = { title: "Your playlists" };

export default function PlaylistsPage() {
  return <PlaylistsIndexView />;
}
