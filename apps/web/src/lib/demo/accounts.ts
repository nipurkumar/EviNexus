import type { FixtureRole } from "@/lib/fixtures/workspace";

export const DEMO_PASSWORD = "EviNexusDemo2026!";

export const demoAccounts: {
  role: FixtureRole;
  email: string;
  title: string;
  description: string;
}[] = [
  {
    role: "administrator",
    email: "admin@demo.evinexus.app",
    title: "Administrator",
    description: "Account management and access governance.",
  },
  {
    role: "investigator",
    email: "investigator@demo.evinexus.app",
    title: "Investigator",
    description: "Investigations, cases and evidence review.",
  },
  {
    role: "analyst",
    email: "analyst@demo.evinexus.app",
    title: "Forensic Analyst",
    description: "File metadata, findings and derived artifacts.",
  },
  {
    role: "custodian",
    email: "custodian@demo.evinexus.app",
    title: "Evidence Custodian",
    description: "Evidence acquisition, integrity and custody.",
  },
  {
    role: "auditor",
    email: "auditor@demo.evinexus.app",
    title: "Auditor",
    description: "Integrity verification and audit history.",
  },
];

export const DEMO_SESSION_KEY = "evinexus-public-demo-role";
