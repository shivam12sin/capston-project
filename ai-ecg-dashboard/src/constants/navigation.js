import {
  LayoutDashboard,
  Building2,
  Users,
  FolderHeart,
  Activity,
  FileText,
  Inbox,
  Send,
  BookOpen,
  ShieldCheck,
  Settings,
} from "lucide-react";

export const NAV_ITEMS = [
  { id: "dashboard", path: "/", label: "Dashboard", icon: LayoutDashboard },
  { id: "clinics", path: "/clinics", label: "Clinics", icon: Building2 },
  { id: "patients", path: "/patients", label: "Patients", icon: Users },
  { id: "studies", path: "/studies", label: "ECG Studies", icon: FolderHeart },
  { id: "analysis", path: "/analysis", label: "ECG Analysis", icon: Activity },
  { id: "reports", path: "/reports", label: "Medical Reports", icon: FileText },
];

export const SHARING_NAV_ITEMS = [
  { id: "shared-with-me", path: "/shared-with-me", label: "Shared With Me", icon: Inbox },
  { id: "sent-reports", path: "/sent-reports", label: "Sent Reports", icon: Send },
];

export const SECONDARY_NAV_ITEMS = [
  { id: "system", path: "/research", label: "AI Research & Model", icon: BookOpen },
  { id: "security-audit", path: "/security-audit", label: "Security & Audit", icon: ShieldCheck },
  { id: "settings", path: "/settings", label: "Settings", icon: Settings },
];

export const ALL_NAV_ITEMS = [
  ...NAV_ITEMS,
  ...SHARING_NAV_ITEMS,
  ...SECONDARY_NAV_ITEMS,
];

export const PAGE_PATH_BY_ID = {
  dashboard: "/",
  clinics: "/clinics",
  patients: "/patients",
  studies: "/studies",
  analysis: "/analysis",
  reports: "/reports",
  "secure-reports": "/shared-with-me",
  "shared-with-me": "/shared-with-me",
  "sent-reports": "/sent-reports",
  system: "/research",
  "security-audit": "/security-audit",
  settings: "/settings",
};
