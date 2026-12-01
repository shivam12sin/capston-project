import {
  LayoutDashboard,
  Activity,
  FileText,
  ShieldCheck,
} from "lucide-react";

export const NAV_ITEMS = [
  { id: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { id: "analysis", label: "ECG Analysis", icon: Activity },
  { id: "reports", label: "Reports", icon: FileText },
  { id: "secure-reports", label: "Secure Transmission", icon: ShieldCheck },
];
