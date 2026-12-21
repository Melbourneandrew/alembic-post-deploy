import localFont from "next/font/local";
import "./style.css";
import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import Search from "./search";

const sans = localFont({
  src: "../node_modules/@fontsource-variable/ibm-plex-sans/files/ibm-plex-sans-latin-wght-normal.woff2",
  weight: "100 700",
  variable: "--plex-sans",
  display: "optional",
});

const mono = localFont({
  src: "../node_modules/@fontsource/ibm-plex-mono/files/ibm-plex-mono-latin-400-normal.woff2",
  weight: "400",
  variable: "--plex-mono",
  display: "optional",
  adjustFontFallback: false,
});

export const metadata = {
  icons: { icon: `${process.env.NEXT_PUBLIC_BASE_PATH ?? ""}/favicon.svg` },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable}`}>
      <body>
        <a className="skip" href="#content">
          Skip to content
        </a>
        <header>
          <div>
            <Link href="/" className="brand">
              alembic-post-deploy
            </Link>
            <Search />
            <a
              className="repo"
              href="https://github.com/Melbourneandrew/alembic-post-deploy"
              aria-label="GitHub repository"
            >
              GitHub <ArrowUpRight size={15} />
            </a>
          </div>
        </header>
        {children}
      </body>
    </html>
  );
}
