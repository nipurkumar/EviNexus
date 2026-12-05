import { Suspense } from "react";
import { notFound } from "next/navigation";
import { OperationsView } from "./operations";
import { Dashboard } from "./dashboard";
import { Collection, CreateRecord, CaseDetail, InvestigationDetail } from "./records";
import { EvidenceDetail } from "./evidence-detail";
import { Acquire, AttemptView } from "./acquisition";

export function WorkbenchRoute({ segments, uncertain = false }: { segments: string[]; uncertain?: boolean }) {
  const [section, id, view, item, extra] = segments;
  if (extra) notFound();
  let page;
  if (!section) page = <Dashboard />;
  else if (["queue", "administration", "system-audit"].includes(section) && !id) page = <OperationsView view={section} />;
  else if (section === "investigations" && !item) {
    if (!id) page = <Collection type="investigations" />;
    else if (id === "new" && !view) page = <CreateRecord />;
    else if (!view || view === "new-case") page = <InvestigationDetail key={id} id={id} create={view === "new-case"} />;
  } else if (section === "cases") {
    if (!id) page = <Collection type="cases" />;
    else if (!item && ["reports", "audit", "retention"].includes(view)) page = <OperationsView view={view} caseId={id} />;
    else if (view === "acquire") page = <Acquire key={id} caseId={id} retryId={item} />;
    else if (view === "evidence" && item) page = <EvidenceDetail key={item} caseId={id} id={item} />;
    else if (!item && (!view || view === "evidence" || view === "members")) page = <CaseDetail key={id} id={id} view={view === "evidence" || view === "members" ? view : undefined} />;
  } else if (section === "attempts" && id && !view) page = <AttemptView key={id} id={id} uncertain={uncertain} />;
  if (!page) notFound();
  return <Suspense fallback={<p role="status">Loading workspace view…</p>}>{page}</Suspense>;
}
