"use client";

import { useEffect, useState } from "react";
import type { TOCItemType } from "fumadocs-core/toc";

export function Outline({ items }: { items: TOCItemType[] }) {
  const [active, setActive] = useState(items[0]?.url);
  useEffect(() => {
    const headings = items.map((item) =>
      document.getElementById(decodeURIComponent(item.url.slice(1))),
    );
    function update() {
      let current = items[0]?.url;
      for (const [i, heading] of headings.entries()) {
        if (heading && heading.getBoundingClientRect().top <= 140)
          current = items[i].url;
      }
      if (
        window.innerHeight + window.scrollY >=
        document.documentElement.scrollHeight - 2
      )
        current = items.at(-1)?.url ?? current;
      setActive(current);
    }
    update();
    window.addEventListener("scroll", update, { passive: true });
    return () => window.removeEventListener("scroll", update);
  }, [items]);
  return (
    <aside>
      <strong>On This Page</strong>
      {items.map((t) => (
        <a
          key={t.url}
          href={t.url}
          aria-current={active === t.url ? "location" : undefined}
        >
          {t.title}
        </a>
      ))}
    </aside>
  );
}
