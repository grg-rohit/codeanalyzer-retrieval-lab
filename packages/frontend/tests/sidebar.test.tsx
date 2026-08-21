/**
 * Sidebar component — Phase 0 smoke tests.
 *
 * Verifies that the nav renders all expected links and marks the
 * active item correctly.
 */

import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { Sidebar } from "@/components/Sidebar";

// Mock Next.js router hooks used inside Sidebar
vi.mock("next/navigation", () => ({
  usePathname: () => "/graph",
}));

vi.mock("next/link", () => ({
  default: ({ href, children, ...props }: React.AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

describe("Sidebar", () => {
  it("renders all navigation items", () => {
    render(<Sidebar />);
    expect(screen.getByText("Home")).toBeInTheDocument();
    expect(screen.getByText("Repositories")).toBeInTheDocument();
    expect(screen.getByText("Graph")).toBeInTheDocument();
    expect(screen.getByText("Search")).toBeInTheDocument();
    expect(screen.getByText("Chat")).toBeInTheDocument();
  });

  it("marks the active page with aria-current=page", () => {
    render(<Sidebar />);
    const activeLink = screen.getByText("Graph").closest("a");
    expect(activeLink).toHaveAttribute("aria-current", "page");
  });

  it("does not mark inactive pages", () => {
    render(<Sidebar />);
    const inactiveLink = screen.getByText("Chat").closest("a");
    expect(inactiveLink).not.toHaveAttribute("aria-current", "page");
  });
});
