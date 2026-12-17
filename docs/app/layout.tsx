import "@fontsource-variable/ibm-plex-sans";
import "@fontsource/ibm-plex-mono/400.css";
import "./style.css";
import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import Search from "./search";

const mark = (process.env.NEXT_PUBLIC_BASE_PATH ?? "") + "/mark.svg";
export const metadata = { icons: { icon: mark } };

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
              <img src={mark} width="34" height="34" alt="" />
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
