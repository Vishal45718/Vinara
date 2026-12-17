import { HomeFeed } from "@/components/discovery/HomeFeed";
import { PageHeader } from "@/components/ui/PageHeader";

export default function HomePage() {
  return (
    <>
      <PageHeader title="Good to see you">
        Trending tracks and new releases from independent artists.
      </PageHeader>
      <HomeFeed />
    </>
  );
}
