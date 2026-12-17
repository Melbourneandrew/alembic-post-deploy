"use client";
import Link from "next/link";
import { Search as Glass, X } from "lucide-react";
import { useRef, useEffect, useState } from "react";
import { useStaticSearch } from "fumadocs-core/search/client";

export default function Search() {
  const ref = useRef<HTMLDialogElement>(null);
  const [modifier, setModifier] = useState("Ctrl");
  const { search, onSearchChange, data, error, isLoading } = useStaticSearch({
    from: (process.env.NEXT_PUBLIC_BASE_PATH ?? "") + "/search.json",
  });
  useEffect(() => {
    if (/Mac|iPhone|iPad/.test(navigator.platform)) setModifier("⌘");
    const open = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        ref.current?.showModal();
      }
    };
    window.addEventListener("keydown", open);
    return () => window.removeEventListener("keydown", open);
  }, []);
  return (
    <>
      <button
        className="search"
        aria-label="Search docs"
        onClick={() => ref.current?.showModal()}
      >
        <Glass size={16} />
        <span>Search docs</span>
        <kbd>{modifier} K</kbd>
      </button>
      <dialog
        ref={ref}
        aria-label="Search docs"
        onClose={() => onSearchChange("")}
        onKeyDown={(event) => {
          const links = Array.from(event.currentTarget.querySelectorAll("a"));
          const input = event.currentTarget.querySelector("input");
          if (
            event.key === "Enter" &&
            event.target === input &&
            data?.query === search
          ) {
            event.preventDefault();
            links[0]?.click();
          }
          if (!links.length || !["ArrowDown", "ArrowUp"].includes(event.key))
            return;
          event.preventDefault();
          const i = links.findIndex((link) => link === event.target);
          if (event.key === "ArrowDown") (links[i + 1] ?? input)?.focus();
          else (i === -1 ? links.at(-1) : (links[i - 1] ?? input))?.focus();
        }}
      >
        <div>
          <input
            type="search"
            value={search}
            placeholder="Search docs…"
            aria-label="Search docs"
            onChange={(e) => onSearchChange(e.target.value)}
          />
          <button onClick={() => ref.current?.close()} aria-label="Close">
            <X />
          </button>
        </div>
        {error
          ? "Unable to load the index."
          : isLoading
            ? "Searching…"
            : data?.items.length === 0
              ? "No results."
              : data?.items.map((item) =>
                  item.type === "table" ? null : (
                    <Link
                      key={item.id}
                      data-kind={item.type}
                      href={item.url}
                      onClick={() => ref.current?.close()}
                    >
                      {item.content}
                    </Link>
                  ),
                )}
      </dialog>
    </>
  );
}
