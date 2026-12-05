"use client";

import { Brand } from "@/components/brand";
import { Button } from "@/components/ui/button";

export default function ErrorBoundary({ reset }: { reset: () => void }) {
  return <main id="main-content" className="public-wrap guard-view" tabIndex={-1}>
    <Brand /><h1>Page unavailable</h1><p role="alert">The page could not load. Try loading it again.</p>
    <Button onClick={reset}>Retry page</Button>
  </main>;
}
