import "@fontsource-variable/ibm-plex-sans";
import "@fontsource/ibm-plex-mono/400.css";
import "./style.css";
import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import Search from "./search";

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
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
