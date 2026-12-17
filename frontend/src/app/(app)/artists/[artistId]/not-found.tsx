import { NotFoundState } from "@/components/catalogue/NotFoundState";

export default function ArtistNotFound() {
  return (
    <NotFoundState
      title="Artist not found"
      message="This artist does not exist or is no longer available."
    />
  );
}
