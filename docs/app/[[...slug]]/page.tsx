import Link from "next/link";
import { notFound } from "next/navigation";
import {
  ArrowRight,
  GitCommitHorizontal,
  Layers2,
  CheckCheck,
} from "lucide-react";
import { source } from "../source";

type Props = { params: Promise<{ slug?: string[] }> };
const sections = [
  "",
  "setup",
  "writing",
  "deployment",
  "recovery",
  "reference",
];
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
function Flow() {
  return (
    <ol className="flow">
      <li>
        <GitCommitHorizontal />
        Before rollout<code>upgrade()</code>
      </li>
      <li>
        <Layers2 />
        Rollout<code>Deploy app</code>
      </li>
      <li>
        <CheckCheck />
        After rollout<code>post_deploy()</code>
      </li>
    </ol>
  );
}
export default async function Page({ params }: Props) {
  const page = source.getPage((await params).slug);
  if (!page) notFound();
  const pages = sections.map((section) =>
    source.getPage(section ? [section] : [])!,
  );
  const index = pages.findIndex((p) => p.url === page.url);
  const next = pages[index + 1];
  const { title, description, body: Body, toc } = page.data;
  const chapters = pages.map((p, i) => (
    <Link
      href={p.url}
      key={p.url}
      aria-current={i === index ? "page" : undefined}
    >
      <span>0{i + 1}</span>
      {p.data.title}
    </Link>
  ));
  return (
    <main>
      <nav aria-label="Chapters">
        <small>Field manual</small>
        <div>{chapters}</div>
        <details>
          <summary>Chapters · {title}</summary>
          {chapters}
        </details>
      </nav>
      <article>
        <small>
          Chapter 0{index + 1} / {String(pages.length).padStart(2, "0")}
        </small>
        <h1>{index === 0 ? "Post-deploy migrations" : title}</h1>
        <p className="lead">{description}</p>
        {index === 0 && <Flow />}
        <Body
          components={{
            a: ({ href, children }) =>
              href?.startsWith("/") ? (
                <Link href={href}>{children}</Link>
              ) : (
                <a href={href}>{children}</a>
              ),
          }}
        />
        {next && (
          <footer>
            <Link href={next.url}>
              Next · {next.data.title}
              <ArrowRight size={18} />
            </Link>
          </footer>
        )}
      </article>
      <aside>
        <small>On this page</small>
        {toc.map((t) => (
          <a key={t.url} href={t.url}>
            {t.title}
          </a>
        ))}
      </aside>
    </main>
  );
}
