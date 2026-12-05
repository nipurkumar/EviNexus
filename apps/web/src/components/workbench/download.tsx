"use client";

import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { RequestError } from "./shared";

export function AttachmentDownload({ load, filename, children }: {
  load: () => Promise<Response>; filename: string; children: string;
}) {
  const download = useMutation({
    mutationFn: async () => {
      const response = await load();
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
    },
  });
  return <>
    <Button variant="secondary" disabled={download.isPending} onClick={() => download.mutate()}>
      {download.isPending ? "Preparing verified attachment…" : children}
    </Button>
    {download.isError && <RequestError error={download.error} />}
  </>;
}
