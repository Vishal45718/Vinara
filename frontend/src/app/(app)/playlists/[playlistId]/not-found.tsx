import { NotFoundState } from "@/components/catalogue/NotFoundState";

export default function PlaylistNotFound() {
  return (
    <NotFoundState
      title="Playlist not found"
      message="This playlist does not exist or is private."
    />
  );
}
