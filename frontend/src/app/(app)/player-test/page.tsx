import { notFound } from "next/navigation";
import { PlayerTestHarness } from "./PlayerTestHarness";

export default function PlayerTestPage() {
  if (process.env.NODE_ENV === "production") notFound();
  return <PlayerTestHarness />;
}
