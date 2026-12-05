import Link from "next/link";
import { ArrowDown, ArrowUpRight, ClipboardList, FileLock2, Fingerprint, Link2 } from "lucide-react";
import { Brand } from "@/components/brand";
import { Button } from "@/components/ui/button";

const stages = [
  { title: "Acquire", Icon: FileLock2, description: "Record where a file came from, who submitted it and when. Preserve the original bytes." },
  { title: "Verify", Icon: Fingerprint, description: "Compute SHA-256 at acquisition and compare it with the bytes read back from storage." },
  { title: "Review", Icon: ClipboardList, description: "Follow custody events and review analysis results alongside their source evidence." },
];

export default function LandingPage() {
  return <>
    <header className="public-header">
      <div className="public-wrap header-inner">
        <Brand />
        <nav aria-label="Public navigation">
          <a className="desktop-link" href="#workflow">Workflow</a>
          <a className="desktop-link" href="#integrity">Integrity</a>
          <Button asChild variant="secondary"><Link href="/sign-in">Sign in <ArrowUpRight aria-hidden="true" size={16} /></Link></Button>
        </nav>
      </div>
    </header>
    <main id="main-content" tabIndex={-1}>
      <section className="public-wrap hero" aria-labelledby="landing-title">
        <div>
          <h1 id="landing-title">Digital Evidence.<br />Verified Integrity.</h1>
          <p className="hero-copy">A digital evidence workspace for investigation teams. Preserve originals, trace custody, and verify what was stored.</p>
          <div className="hero-actions">
            <Button asChild><Link href="/demo">Live demo <ArrowUpRight aria-hidden="true" size={17} /></Link></Button>
            <Button asChild variant="secondary"><Link href="/sign-in">Sign in</Link></Button>
            <a className="text-action" href="#workflow">See how it works <ArrowDown aria-hidden="true" size={16} /></a>
          </div>
        </div>
        <section className="workflow-frame" id="workflow" aria-labelledby="workflow-title">
          <header><Link2 aria-hidden="true" size={20} /><h2 id="workflow-title">Evidence lifecycle</h2></header>
          <ol>
            {stages.map(({ title, Icon, description }) => <li key={title}>
              <span className="stage-icon"><Icon aria-hidden="true" size={21} /></span>
              <div><h3>{title}</h3><p>{description}</p></div>
            </li>)}
          </ol>
        </section>
      </section>
      <section className="integrity-band" id="integrity" aria-labelledby="integrity-title">
        <div className="public-wrap integrity-content">
          <div>
            <h2 id="integrity-title">What verification establishes</h2>
            <p>A matching SHA-256 digest supports byte equality at the time of the check. Evidence origin, authorship and interpretation require separate review.</p>
          </div>
          <dl>
            <div><dt>Originals and findings</dt><dd>Keep derived artifacts separate and retain their provenance.</dd></div>
            <div><dt>Custody history</dt><dd>Record handoffs and their actors in a tamper-evident sequence.</dd></div>
            <div><dt>Case-scoped access</dt><dd>Evaluate evidence access against the person’s role and case membership.</dd></div>
          </dl>
        </div>
      </section>
    </main>
    <footer className="public-footer"><div className="public-wrap footer-inner">
      <Brand /><Link href="/demo">Explore live demo</Link>
    </div></footer>
  </>;
}
