import { cn } from "@/lib/cn";

/** Placeholder artwork tile. Replaced by real cover images when catalogue tasks land. */
export function Cover({ className, rounded = "tile" }: { className?: string; rounded?: "tile" | "full" }) {
  return (
    <div
      aria-hidden="true"
      className={cn(
        "aspect-square bg-raised ring-1 ring-inset ring-line",
        rounded === "full" ? "rounded-full" : "rounded-tile",
        className,
      )}
    />
  );
}
