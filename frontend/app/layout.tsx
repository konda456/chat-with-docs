import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Chat with your documents",
  description: "Grounded answers with verifiable citations.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
