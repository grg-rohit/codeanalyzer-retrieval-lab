"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { clsx } from "clsx";

const navItems = [
  { href: "/",             label: "Home"         },
  { href: "/repositories", label: "Repositories" },
  { href: "/graph",        label: "Graph"        },
  { href: "/search",       label: "Search"       },
  { href: "/chat",         label: "Chat"         },
];

export function Sidebar() {
  const pathname = usePathname();

  return (
    <nav
      className="w-[var(--sidebar-width)] shrink-0 bg-gray-900 border-r border-gray-800 flex flex-col py-6 px-3 gap-1"
      aria-label="Main navigation"
    >
      <span className="px-3 mb-4 text-sm font-bold text-brand-500 tracking-widest uppercase">
        CodeAnalyzer
      </span>

      {navItems.map((item) => {
        const active = pathname === item.href || (item.href !== "/" && pathname.startsWith(item.href));
        return (
          <Link
            key={item.href}
            href={item.href}
            className={clsx(
              "rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              active
                ? "bg-brand-700 text-white"
                : "text-gray-400 hover:bg-gray-800 hover:text-white"
            )}
            aria-current={active ? "page" : undefined}
          >
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}
