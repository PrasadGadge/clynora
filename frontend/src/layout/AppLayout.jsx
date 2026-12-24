import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity, ChevronRight, LogOut, Menu, X,
} from "lucide-react";
import { Toaster } from "sonner";
import { TEST_IDS } from "../constants/testIds/clinbridge";
import { ROLE_LABEL } from "../constants/roles";
import { useAuth } from "../auth/AuthContext";
import BrandMark from "../components/BrandMark";
import { getVisibleNavigationGroups } from "./navigation";

function getBreadcrumb(pathname) {
  if (pathname === "/app" || pathname === "/app/") return "Overview";
  if (pathname.startsWith("/app/new")) return "New Referral";
  if (/^\/app\/referrals\/[^/]+/.test(pathname)) return "Referral Workspace";
  if (pathname.startsWith("/app/referrals")) return "Referrals";
  if (pathname.startsWith("/app/work-queue")) return "My Work Queue";
  if (pathname.startsWith("/app/tracking")) return "Handover Tracking";
  if (pathname.startsWith("/app/directory")) return "Directory";
  if (pathname.startsWith("/app/about")) return "Product Information";
  return "Workspace";
}

export function Navigation({ role, mobile = false, onNavigate }) {
  const groups = getVisibleNavigationGroups(role);
  return (
    <nav className={mobile ? "app-nav app-nav--mobile" : "app-nav"} aria-label="Primary navigation">
      {groups.map((group) => {
        const items = group.items;
        return (
          <div className="app-nav__group" key={group.label}>
            <div className="app-nav__label">{group.label}</div>
            {items.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                data-testid={mobile ? `${item.testId}-mobile` : item.testId}
                onClick={onNavigate}
                className={({ isActive }) => `app-nav__link${isActive ? " is-active" : ""}`}
              >
                <item.icon aria-hidden="true" />
                <span>{item.label}</span>
                {item.to === "/app/new" && <span className="app-nav__shortcut">Create</span>}
              </NavLink>
            ))}
          </div>
        );
      })}
      <div className="app-nav__note">
        <Activity aria-hidden="true" />
        <span>AI assists with documentation. Clinicians review and approve handovers.</span>
      </div>
    </nav>
  );
}

export default function AppLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const { user, signOut } = useAuth();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const breadcrumb = getBreadcrumb(location.pathname);

  useEffect(() => setMobileNavOpen(false), [location.pathname]);

  useEffect(() => {
    if (!mobileNavOpen) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") setMobileNavOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileNavOpen]);

  const handleSignOut = () => {
    signOut();
    navigate("/login", { replace: true });
  };

  return (
    <>
      <Toaster position="top-right" richColors />
      <div className="app-shell">

      <aside className="app-sidebar" aria-label="Application sidebar">
        <Link to="/app" className="app-sidebar__brand" data-testid={TEST_IDS.sidebarBrand}>
          <BrandMark subtitle="Clinical handover coordination" />
        </Link>
        <Navigation role={user.role} />
        <div className="app-sidebar__footer">
          <span className="app-sidebar__footer-mark"><Activity aria-hidden="true" /></span>
          <span><strong>ClinBridge</strong><small>Information quality &amp; coordination</small></span>
        </div>
      </aside>

      <div className="app-main">
        <header className="app-header">
          <div className="app-header__leading">
            <button
              type="button"
              className="app-header__menu"
              aria-label={mobileNavOpen ? "Close navigation" : "Open navigation"}
              aria-expanded={mobileNavOpen}
              aria-controls="mobile-primary-navigation"
              onClick={() => setMobileNavOpen((open) => !open)}
            >
              {mobileNavOpen ? <X aria-hidden="true" /> : <Menu aria-hidden="true" />}
            </button>
            <div className="app-header__mobile-brand"><BrandMark compact /></div>
            <div className="app-breadcrumb" aria-label="Breadcrumb">
              <span>Workspace</span><ChevronRight aria-hidden="true" /><strong>{breadcrumb}</strong>
            </div>
          </div>

          <div className="app-header__user">
            <div className="app-user">
              <span className="app-user__avatar" aria-hidden="true">{(user.fullName || user.username).slice(0, 1).toUpperCase()}</span>
              <span className="app-user__identity"><strong>{user.fullName || user.username}</strong><small>{ROLE_LABEL[user.role]}</small></span>
            </div>
            <button type="button" className="app-header__signout" onClick={handleSignOut} data-testid="logout-btn">
              <LogOut aria-hidden="true" /><span>Sign out</span>
            </button>
          </div>
        </header>

        {mobileNavOpen && (
          <div className="app-mobile-panel" id="mobile-primary-navigation">
            <Navigation role={user.role} mobile onNavigate={() => setMobileNavOpen(false)} />
          </div>
        )}

        <main className="app-content" id="main-content" tabIndex={-1}>
          <Outlet />
        </main>

        <footer className="app-footer">
          <ShieldFooter />
          <span>ClinBridge organizes referral information; clinicians remain responsible for clinical decisions.</span>
        </footer>
      </div>
      </div>
    </>
  );
}

function ShieldFooter() {
  return <span className="app-footer__label">Clinician-led workflow</span>;
}
