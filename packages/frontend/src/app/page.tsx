import Link from "next/link";

const cards = [
  { href: "/repositories", label: "Repositories", desc: "Add and scan codebases" },
  { href: "/graph",        label: "Graph",         desc: "Interactive relationship graph" },
  { href: "/search",       label: "Search",        desc: "Semantic code search" },
  { href: "/chat",         label: "Chat",          desc: "Ask questions about your code" },
];

export default function HomePage() {
  return (
    <div className="max-w-3xl mx-auto py-12">
      <h1 className="text-3xl font-bold mb-2">CodeAnalyzer</h1>
      <p className="text-gray-400 mb-10">
        Offline-first hybrid code intelligence platform
      </p>
      <div className="grid grid-cols-2 gap-4">
        {cards.map((c) => (
          <Link
            key={c.href}
            href={c.href}
            className="rounded-xl border border-gray-800 bg-gray-900 p-6 hover:border-brand-500 transition-colors"
          >
            <h2 className="text-lg font-semibold mb-1">{c.label}</h2>
            <p className="text-sm text-gray-400">{c.desc}</p>
          </Link>
        ))}
      </div>
    </div>
  );
}
