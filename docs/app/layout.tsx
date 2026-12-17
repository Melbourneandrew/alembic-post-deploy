import "@fontsource-variable/source-serif-4";
import "@fontsource-variable/inter";
import "@fontsource/ibm-plex-mono/400.css";
import "./style.css";
import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import Search from "./search";

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header>
          <div>
            <Link href="/" className="brand">
              <svg width="35" height="32" viewBox="0 0 35 32" aria-hidden>
                <path
                  d="M0 29L14 3h7L7 29zm12 0L24 7l4 7-8 15zM25 29l6-11 4 11z"
                  fill="currentColor"
                />
              </svg>
              alembic-post-deploy
            </Link>
            <Search />
            <a
              href="https://github.com/Melbourneandrew/alembic-post-deploy"
              aria-label="GitHub repository"
            >
              <span>GitHub</span> <ArrowUpRight size={16} />
            </a>
          </div>
        </header>
        {children}
      </body>
    </html>
  );
}
