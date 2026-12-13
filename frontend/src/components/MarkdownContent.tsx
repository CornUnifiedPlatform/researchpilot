import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { cn } from "@/lib/utils";

const components: Components = {
  h1: ({ children }) => <h1 className="mt-6 mb-3 text-xl font-semibold first:mt-0">{children}</h1>,
  h2: ({ children }) => <h2 className="mt-6 mb-3 text-lg font-semibold first:mt-0">{children}</h2>,
  h3: ({ children }) => <h3 className="mt-5 mb-2 text-base font-semibold first:mt-0">{children}</h3>,
  h4: ({ children }) => <h4 className="mt-4 mb-2 text-base font-semibold first:mt-0">{children}</h4>,
  h5: ({ children }) => <h5 className="mt-4 mb-2 text-base font-semibold first:mt-0">{children}</h5>,
  h6: ({ children }) => <h6 className="mt-4 mb-2 text-base font-semibold first:mt-0">{children}</h6>,
  p: ({ children }) => <p className="my-3 first:mt-0 last:mb-0">{children}</p>,
  ul: ({ children }) => <ul className="my-3 list-disc space-y-1 pl-6 first:mt-0 last:mb-0">{children}</ul>,
  ol: ({ children, start }) => <ol start={start} className="my-3 list-decimal space-y-1 pl-6 first:mt-0 last:mb-0">{children}</ol>,
  li: ({ children }) => <li className="pl-1">{children}</li>,
  a: ({ children, href }) => <a href={href} target="_blank" rel="noreferrer" className="text-blue-700 underline decoration-blue-200 underline-offset-4 hover:decoration-blue-700">{children}</a>,
  blockquote: ({ children }) => <blockquote className="my-4 border-l-2 border-border pl-4 text-muted-foreground">{children}</blockquote>,
  pre: ({ children }) => <pre className="my-4 max-w-full overflow-x-auto rounded-md border bg-muted/50 p-4 text-sm leading-6 [overflow-wrap:normal] [&_code]:bg-transparent [&_code]:p-0">{children}</pre>,
  code: ({ children, className }) => <code className={cn("rounded bg-muted px-1 py-0.5 font-mono text-sm", className)}>{children}</code>,
  table: ({ children }) => <div className="my-4 max-w-full overflow-x-auto rounded-md border"><table className="w-full border-collapse text-sm">{children}</table></div>,
  thead: ({ children }) => <thead className="bg-muted/50 text-left">{children}</thead>,
  th: ({ children, style }) => <th style={style} className="border-b px-4 py-3 font-medium whitespace-nowrap">{children}</th>,
  td: ({ children, style }) => <td style={style} className="border-b px-4 py-3 align-top last:border-b-0">{children}</td>,
  hr: () => <hr className="my-6 border-border" />,
  img: ({ src, alt }) => <img className="my-4 h-auto max-w-full rounded-md" src={src} alt={alt ?? ""} loading="lazy" />,
};

/** CommonMark/GFM only: raw HTML stays inert and unsafe URL schemes are rejected. */
export function MarkdownContent({ children, className, overrides }: { children: string; className?: string; overrides?: Components }) {
  return <div className={cn("markdown-body min-w-0 max-w-full text-base leading-7 [overflow-wrap:anywhere]", className)}>
    <ReactMarkdown remarkPlugins={[remarkGfm]} components={{ ...components, ...overrides }}>{children}</ReactMarkdown>
  </div>;
}
