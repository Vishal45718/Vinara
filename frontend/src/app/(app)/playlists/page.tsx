import type { Metadata } from "next";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "Your playlists" };

export default function PlaylistsPage() {
  return (
    <>
      <PageHeader title="Your playlists" />
      <EmptyState title="You have no playlists">Create a playlist to collect songs you want to keep together.</EmptyState>
      <div className="mt-6 flex justify-center">
        <Button disabled>Create playlist</Button>
      </div>
    </>
  );
}
