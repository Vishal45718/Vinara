import type { Metadata } from "next";
import type { ReactNode } from "react";
import { SessionProvider } from "@/hooks/useSession";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Sonara", template: "%s · Sonara" },
  description: "Stream music from independent artists.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <SessionProvider>{children}</SessionProvider>
      </body>
    </html>
  );
}
