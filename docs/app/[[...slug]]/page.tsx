import Link from "next/link";
import { notFound } from "next/navigation";
import {
  ArrowRight,
  ArrowLeft,
  BookOpen,
  Lightbulb,
  Settings2,
  FileCode2,
  Rocket,
  History,
  TerminalSquare,
  Menu,
  ChevronDown,
} from "lucide-react";
import { source } from "../source";
import { CodeBlock } from "../code-block";
import { Outline } from "../outline";

type Props = { params: Promise<{ slug?: string[] }> };
const sections = [
  {
    title: "Getting Started",
    pages: [
      ["why", Lightbulb],
      ["", BookOpen],
      ["setup", Settings2],
    ],
  },
  {
    title: "Guides",
    pages: [
      ["writing", FileCode2],
      ["deployment", Rocket],
      ["recovery", History],
    ],
  },
  { title: "Reference", pages: [["reference", TerminalSquare]] },
] as const;

export function generateStaticParams() {
  return source.generateParams();
}
export async function generateMetadata({ params }: Props) {
  const page = source.getPage((await params).slug);
  return {
    title: page?.data.title + " · alembic-post-deploy",
    description: page?.data.description,
  };
}

export default async function Page({ params }: Props) {
  const page = source.getPage((await params).slug);
  if (!page) notFound();
  const groups = sections.map((group) => ({
    title: group.title,
    pages: group.pages.map(([slug, Icon]) => ({
      page: source.getPage(slug ? [slug] : [])!,
      Icon,
    })),
  }));
  const pages = groups.flatMap((group) => group.pages);
  const index = pages.findIndex((entry) => entry.page.url === page.url);
  const previous = pages[index - 1]?.page;
  const next = pages[index + 1]?.page;
  const { title, description, body: Body, toc } = page.data;
  const links = groups.map((group) => (
    <div className="group" key={group.title}>
      <strong>{group.title}</strong>
      {group.pages.map(({ page: p, Icon }) => (
        <Link
          key={p.url}
          href={p.url}
          aria-current={p.url === page.url ? "page" : undefined}
        >
          <Icon size={17} />
          {p.data.title}
        </Link>
      ))}
    </div>
  ));
  return (
    <main>
      <nav aria-label="Docs">
        <div>{links}</div>
        <details>
          <summary>
            <Menu size={17} />
            {title}
            <ChevronDown size={16} />
          </summary>
          {links}
        </details>
      </nav>
      <article id="content">
        <h1>{title}</h1>
        <p className="lead">
          {description}{" "}
          {page.slugs.length === 0 && <Link href="/why/">Why?</Link>}
        </p>
        <Body
          components={{
            pre: CodeBlock,
            a: ({ href, children }) =>
              href?.startsWith("/") ? (
                <Link href={href}>{children}</Link>
              ) : (
                <a href={href}>{children}</a>
              ),
          }}
        />
        <footer>
          {previous && (
            <Link href={previous.url}>
              <ArrowLeft size={16} />
              {previous.data.title}
            </Link>
          )}
          {next && (
            <Link rel="next" href={next.url}>
              {next.data.title}
              <ArrowRight size={16} />
            </Link>
          )}
        </footer>
      </article>
      <Outline items={toc} />
    </main>
  );
}
