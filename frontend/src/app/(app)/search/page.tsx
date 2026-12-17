import type { Metadata } from "next";
import { SearchView } from "@/components/search/SearchView";
import { PageHeader } from "@/components/ui/PageHeader";

export const metadata: Metadata = { title: "Search" };

export default function SearchPage() {
  return (
    <>
      <PageHeader title="Search">Find songs, artists, and albums across Sonara.</PageHeader>
      <SearchView />
    </>
  );
}
