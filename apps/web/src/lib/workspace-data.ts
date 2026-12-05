import type { components } from "./api.generated";

export type Data = components["schemas"];
export type Page<T> = { items: T[]; next_cursor: string | null };
export type ListOptions = {
  state?: string;
  sort?: "newest" | "oldest";
  limit?: number;
  cursor?: string;
  investigation_id?: string;
  signal?: AbortSignal;
};
export type UploadInput = Data["AcquisitionInput"];
export type TransferProgress = (sent: number | null) => void;

export interface Operations {
  reports(id: string, options: ListOptions): Promise<Page<Data["Report"]>>;
  versions(id: string, options: ListOptions): Promise<Page<Data["ReportVersion"]>>;
  draft(id: string): Promise<Data["ReportDraft"]>;
  createReport(id: string, input: Data["ReportDraftInput"], key: string): Promise<Data["Report"]>;
  publish(id: string, version: number, input: Data["ReportPublishInput"], key: string): Promise<Data["ReportVersion"]>;
  checkpoints(id: string, options: ListOptions): Promise<Page<Data["CheckpointHead"]>>;
  systemAudit(options: ListOptions): Promise<Page<Data["LedgerEvent"]>>;
  users(options: ListOptions): Promise<Page<Data["Account"]>>;
  issueToken?(id: string, purpose: "activation" | "reset"): Promise<Data["BootstrapToken"]>;
  invite(email: string, key: string): Promise<Data["Account"]>;
  eligibility(user: Data["Account"], input: Data["EligibilityInput"]): Promise<Data["Account"]>;
  status(user: Data["Account"], input: Data["AccountStatusInput"]): Promise<Data["Account"]>;
  policies(options: ListOptions): Promise<Page<Data["RetentionPolicy"]>>;
  createPolicy(input: Data["RetentionPolicyInput"], key: string): Promise<Data["RetentionPolicy"]>;
  retention(id: string): Promise<Data["Retention"]>;
  setRetention(id: string, version: number, input: Data["RetentionInput"]): Promise<Data["Retention"]>;
}

export interface WorkspaceData {
  demoReportSnapshot?(versionId: string): string | null;

  operations?: Operations;
  summary?(signal?: AbortSignal): Promise<Data["DashboardSummary"]>;
  caseAccess?(id: string, signal?: AbortSignal): Promise<Data["CaseAccess"]>;
  downloadOriginal?(id: string): Promise<Response>;
  downloadArtifact?(id: string): Promise<Response>;
  investigations(options: ListOptions): Promise<Page<Data["Investigation"]>>;
  investigation(id: string, signal?: AbortSignal): Promise<Data["Investigation"]>;
  createInvestigation(input: Data["TitleInput"], key: string): Promise<Data["Investigation"]>;
  cases(options: ListOptions): Promise<Page<Data["Case"]>>;
  case(id: string, signal?: AbortSignal): Promise<Data["Case"]>;
  createCase(id: string, input: Data["TitleInput"], key: string): Promise<Data["Case"]>;
  memberships(id: string, options: ListOptions): Promise<Page<Data["Membership"]>>;
  setMember(caseId: string, userId: string, version: number, body: Data["MembershipInput"]): Promise<void>;
  revokeMember(caseId: string, userId: string, version: number, reason: string): Promise<void>;
  evidence(caseId: string, options: ListOptions): Promise<Page<Data["Evidence"]>>;
  evidenceItem(id: string, signal?: AbortSignal): Promise<Data["Evidence"]>;
  checks(id: string, options: ListOptions): Promise<Page<Data["IntegrityCheck"]>>;
  jobs(id: string, options: ListOptions): Promise<Page<Data["AnalysisJob"]>>;
  activity(id: string, options: ListOptions): Promise<Page<Data["LedgerEvent"]>>;
  acquire(caseId: string, input: UploadInput, key: string): Promise<Data["Acquisition"]>;
  retryAcquisition(item: Data["Evidence"], input: UploadInput, key: string): Promise<Data["Acquisition"]>;
  acquisition(id: string, signal?: AbortSignal): Promise<Data["Acquisition"]>;
  upload(id: string, file: File, progress: TransferProgress, signal: AbortSignal): Promise<Data["Acquisition"]>;
  requestCheck(id: string, key: string): Promise<Data["IntegrityCheck"]>;
  check(id: string, signal?: AbortSignal): Promise<Data["IntegrityCheck"]>;
  transfers(id: string, options: ListOptions): Promise<Page<Data["Transfer"]>>;
  custody(id: string, options: ListOptions): Promise<Page<Data["LedgerEvent"]>>;
  proposeTransfer(id: string, input: Data["TransferInput"], key: string): Promise<Data["Transfer"]>;
  decideTransfer(item: Data["Transfer"], input: Data["TransferDecision"], key: string): Promise<Data["Transfer"]>;
  requestAnalysis(id: string, key: string): Promise<Data["AnalysisJob"]>;
  findings(job: string, options: ListOptions): Promise<Page<Data["Finding"]>>;
  artifacts(job: string, options: ListOptions): Promise<Page<Data["Artifact"]>>;
  duplicates(id: string, options: ListOptions): Promise<Page<Data["Evidence"]>>;
  reauthenticate(password: string): Promise<void>;
}
