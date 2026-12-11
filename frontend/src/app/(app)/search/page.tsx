import type { Metadata } from "next";
import { EmptyState } from "@/components/ui/EmptyState";
import { Input } from "@/components/ui/Input";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "Search" };

export default function SearchPage() {
  return (
    <>
      <PageHeader title="Search" />
      <form role="search" className="mb-8 max-w-xl">
        <Input id="q" name="q" label="Songs, artists, albums" placeholder="What do you want to hear?" disabled />
      </form>
      <EmptyState title="Search is not connected yet">Results for songs, artists and albums will appear here.</EmptyState>
    </>
  );
}
