import { NotFoundState } from "@/components/catalogue/NotFoundState";

export default function AlbumNotFound() {
  return (
    <NotFoundState
      title="Album not found"
      message="This album does not exist or has no available release."
    />
  );
}
