"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

export function MarkdownMessage({ content }: { content: string }) {
  return (
    <div className="space-y-2 text-sm leading-relaxed text-ink">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          p: ({ children }) => <p className="leading-relaxed last:mb-0">{children}</p>,
          strong: ({ children }) => (
            <strong className="font-semibold text-forest">{children}</strong>
          ),
          em: ({ children }) => <em className="italic text-ink">{children}</em>,
          h1: ({ children }) => (
            <h3 className="mt-3 font-serif text-base font-bold text-ink first:mt-0">
              {children}
            </h3>
          ),
          h2: ({ children }) => (
            <h3 className="mt-3 font-serif text-base font-bold text-ink first:mt-0">
              {children}
            </h3>
          ),
          h3: ({ children }) => (
            <h4 className="mt-2.5 font-serif text-sm font-bold text-forest first:mt-0">
              {children}
            </h4>
          ),
          ul: ({ children }) => (
            <ul className="list-disc space-y-1 pl-5 marker:text-forest">{children}</ul>
          ),
          ol: ({ children }) => (
            <ol className="list-decimal space-y-1 pl-5 marker:font-semibold marker:text-forest">
              {children}
            </ol>
          ),
          li: ({ children }) => <li className="leading-relaxed">{children}</li>,
          blockquote: ({ children }) => (
            <blockquote className="border-l-2 border-forest/50 bg-forest-mist/40 px-3 py-1.5 text-xs text-ink-muted">
              {children}
            </blockquote>
          ),
          code: ({ children }) => (
            <code className="rounded bg-paper-warm px-1.5 py-0.5 font-mono text-xs text-forest">
              {children}
            </code>
          ),
          hr: () => <hr className="my-2 border-[#e6decb]" />,
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
