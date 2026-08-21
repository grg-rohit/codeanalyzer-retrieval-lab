import "@testing-library/jest-dom";

// jsdom doesn't implement layout/scrolling, so Element.scrollIntoView is
// simply absent — a long-standing jsdom limitation, not a bug in app code
// (see chat-page.tsx's auto-scroll-to-bottom behavior). Standard test-env
// polyfill: a no-op stub, matching every other jsdom+RTL project's setup.
if (typeof window !== "undefined" && !window.HTMLElement.prototype.scrollIntoView) {
  window.HTMLElement.prototype.scrollIntoView = () => {};
}
