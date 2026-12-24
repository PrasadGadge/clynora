import { Building2, FilePlus2, Files, LayoutDashboard, ListTodo, Route as RouteIcon } from "lucide-react";
import { TEST_IDS } from "../constants/testIds/clinbridge";

export const NAV_GROUPS = [
  {
    label: "Workspace",
    items: [
      { to: "/app", label: "Overview", icon: LayoutDashboard, testId: TEST_IDS.navDashboard, end: true },
      { to: "/app/referrals", label: "Referrals", icon: Files, testId: TEST_IDS.navReferrals },
      { to: "/app/new", label: "New Referral", icon: FilePlus2, testId: TEST_IDS.navNewReferral, roles: ["admin", "referring_clinician"] },
    ],
  },
  {
    label: "Coordination",
    items: [
      { to: "/app/work-queue", label: "My Work Queue", icon: ListTodo, testId: "nav-work-queue" },
      { to: "/app/tracking", label: "Handover Tracking", icon: RouteIcon, testId: TEST_IDS.navTracking },
      { to: "/app/directory", label: "Directory", icon: Building2, testId: "nav-directory" },
    ],
  },
];

export function getVisibleNavigationGroups(role) {
  return NAV_GROUPS.map((group) => ({
    ...group,
    items: group.items.filter((item) => !item.roles || item.roles.includes(role)),
  })).filter((group) => group.items.length > 0);
}
