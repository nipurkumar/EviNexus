import Link from "next/link";
import { Brand } from "@/components/brand";

export default function NotFound() {
  return <main className="public-wrap guard-view" id="main-content" tabIndex={-1}>
    <Brand /><h1>Page unavailable</h1><p>This page may have moved or is outside your workspace.</p>
    <Link href="/">Return to EviNexus</Link>
  </main>;
}
