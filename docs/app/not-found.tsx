import Link from "next/link";

export default function NotFound() {
  return (
    <main>
      <article id="content" style={{ gridColumn: 2 }}>
        <h1>Page Not Found</h1>
        <p>
          Try searching the docs or return to the <Link href="/">Quickstart</Link>.
        </p>
      </article>
    </main>
  );
}
