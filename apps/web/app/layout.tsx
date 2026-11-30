import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "SYNQRA — Every AI. One Intelligence.",
  description: "Unified AI workspace",
  icons: { icon: "/synqra-s.png" },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Manrope:wght@600;700;800&display=swap"
        />
      </head>
      <body>{children}</body>
    </html>
  );
}
