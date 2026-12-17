"use client";

import { Check, Copy, FileCode2, Terminal } from "lucide-react";
import { useEffect, useRef, useState } from "react";

export function CodeBlock({
  children,
  style,
  className,
}: React.ComponentProps<"pre">) {
  const ref = useRef<HTMLPreElement>(null);
  const [state, setState] = useState<"Copy" | "Copied" | "Select to copy">(
    "Copy",
  );
  useEffect(() => {
    if (state === "Copy") return;
    const id = window.setTimeout(() => setState("Copy"), 2200);
    return () => window.clearTimeout(id);
  }, [state]);
  async function copy() {
    if (!ref.current) return;
    try {
      await navigator.clipboard.writeText(ref.current.textContent ?? "");
      setState("Copied");
    } catch {
      setState("Select to copy");
    }
  }
  return (
    <div className="snippet">
      <div className="toolbar">
        <span className="shell">
          <Terminal size={16} /> Terminal
        </span>
        <span className="python">
          <FileCode2 size={16} /> Python
        </span>
        <button aria-live="polite" onClick={copy}>
          {state === "Copied" ? <Check size={14} /> : <Copy size={14} />}
          {state}
        </button>
      </div>
      <pre style={style} className={className} ref={ref} tabIndex={0}>
        {children}
      </pre>
    </div>
  );
}
