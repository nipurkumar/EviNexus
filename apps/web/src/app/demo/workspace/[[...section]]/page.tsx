import { WorkbenchRoute } from "@/components/workbench/routes";

export default async function PublicDemoWorkspace({
  params,
  searchParams,
}: {
  params: Promise<{ section?: string[] }>;
  searchParams: Promise<{ transfer?: string }>;
}) {
  const [{ section = [] }, { transfer }] =
    await Promise.all([params, searchParams]);

  return <WorkbenchRoute
    segments={section}
    uncertain={transfer === "uncertain"}
  />;
}
