import {
  LayoutDashboard,
  Activity,
  FileText,
  ShieldCheck,
  BookOpen,
} from "lucide-react";

export const NAV_ITEMS = [
  { id: "dashboard", label: "Overview", icon: LayoutDashboard },
  { id: "analysis", label: "ECG Analysis", icon: Activity },
  { id: "reports", label: "Reports", icon: FileText },
  { id: "secure-reports", label: "Secure Sharing", icon: ShieldCheck },
];

export const SECONDARY_NAV_ITEMS = [
  { id: "system", label: "System & Research", icon: BookOpen },
];
