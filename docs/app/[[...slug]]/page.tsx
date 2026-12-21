import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowRight, ArrowLeft, Menu, ChevronDown } from "lucide-react";
import { source } from "../source";
import { CodeBlock } from "../code-block";
import { Outline } from "../outline";

type Props = { params: Promise<{ slug?: string[] }> };
const sections = [
  { title: "Getting Started", pages: ["why", "", "setup"] },
  { title: "Guides", pages: ["writing", "deployment", "recovery"] },
  { title: "Reference", pages: ["reference", "api"] },
];

export function generateStaticParams() {
  return source.generateParams();
}
const site = "https://melbourneandrew.github.io/alembic-post-deploy/";
const images = [
  {
    url: site + "social.png",
    width: 1200,
    height: 630,
    alt: "alembic-post-deploy — Two-phase migrations for Alembic",
  },
];

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const page = source.getPage((await params).slug);
  if (!page) notFound();
  const title = page.data.title + " · alembic-post-deploy";
  const preview = {
    title: page.slugs.length ? title : "alembic-post-deploy",
    description: page.data.description,
    images,
  };
  return {
    title,
    description: page.data.description,
    openGraph: {
      ...preview,
      type: "website",
      siteName: "alembic-post-deploy",
      url: site + page.slugs.map((slug) => slug + "/").join(""),
    },
    twitter: { ...preview, card: "summary_large_image" },
  };
}

export default async function Page({ params }: Props) {
  const page = source.getPage((await params).slug);
  if (!page) notFound();
  const groups = sections.map((group) => ({
    title: group.title,
    pages: group.pages.map((slug) => source.getPage(slug ? [slug] : [])!),
  }));
  const pages = groups.flatMap((group) => group.pages);
  const index = pages.findIndex((entry) => entry.url === page.url);
  const previous = pages[index - 1];
  const next = pages[index + 1];
  const { title, description, body: Body, toc } = page.data;
  const links = groups.map((group) => (
    <div className="group" key={group.title}>
      <strong>{group.title}</strong>
      {group.pages.map((p) => (
        <Link
          key={p.url}
          href={p.url}
          aria-current={p.url === page.url ? "page" : undefined}
        >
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
