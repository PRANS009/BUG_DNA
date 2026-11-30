import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = { title: "BugDNA AI", description: "Python debugging and code intelligence." };
export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
