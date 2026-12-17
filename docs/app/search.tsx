"use client";
import Link from "next/link";
import { Search as Glass, X } from "lucide-react";
import { useRef, useEffect } from "react";
import { useStaticSearch } from "fumadocs-core/search/client";

export default function Search() {
  const ref = useRef<HTMLDialogElement>(null);
  const { search, onSearchChange, data, error, isLoading } = useStaticSearch({
    from: (process.env.NEXT_PUBLIC_BASE_PATH ?? "") + "/search.json",
  });
  useEffect(() => {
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
        aria-label="Search manual"
        onClick={() => ref.current?.showModal()}
      >
        <Glass size={16} />
        <span>Search manual</span>
        <kbd>⌘ K</kbd>
      </button>
      <dialog ref={ref} aria-label="Search manual">
        <div>
          <input
            type="search"
            value={search}
            placeholder="Search manual…"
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
