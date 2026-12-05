import Link from "next/link";
import { Fingerprint } from "lucide-react";

export function Brand({ href = "/" }: { href?: string }) {
  return <Link href={href} className="brand">
    <span className="brand-mark"><Fingerprint aria-hidden="true" size={19} strokeWidth={1.75} /></span>
    EviNexus
  </Link>;
}
