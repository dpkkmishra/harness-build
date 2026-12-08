import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import "./globals.css";

// next/font downloads these once at build time and serves them from this
// site, so a visitor's browser never contacts a font service.
const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
  display: "swap",
});
const mono = JetBrains_Mono({
  variable: "--font-jetbrains-mono",
  subsets: ["latin"],
  display: "swap",
});
export const metadata: Metadata = {
  title: "Harness Builder",
  description:
    "Watch an agent harness work: context, model, tools, permissions and the loop, step by step.",
};
const themeScript =
  'try{var t=localStorage.getItem("harness-builder-theme");if(t==="light"||t==="dark")document.documentElement.dataset.theme=t}catch{}';
export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      className={`${inter.variable} ${mono.variable}`}
    >
      <head>
        <script>{themeScript}</script>
      </head>
      <body>{children}</body>
    </html>
  );
}
