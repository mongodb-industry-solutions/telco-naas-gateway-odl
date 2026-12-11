"use client";

// The console shell on VIA: the menu, the operational-exception count, one item per application, and the info wizard.
// The top bar carries the Build notes switch and the banner shown while a source feed is paused; the minimised
// "Ask the ledger" widget is on every page.
// The menu and its applications are the face list's (lib/const/face.js); hidden pages answer by URL.
// The menu follows the order of the content file, "Customers and apps" a link and a group of
// the six applications, a menu that starts hidden and a top-bar button reveals (per tab), no Architecture item, the name, and no menu, no
// top bar and no assistant on the landing page (`/`), which is full screen.
import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { AppLayout } from "@via-ds/components/app-layout";
import { Button } from "@via-ds/components/button";
import {
  SideNav,
  PrimarySideNav,
  SideNavHeader,
  SideNavItem,
  SideNavSection,
  SideNavSectionHeader,
} from "@via-ds/components/side-nav";
import { TopNav, TopNavSlot, TopNavUtilities } from "@via-ds/components/top-nav";
import { Badge } from "@via-ds/components/badge";
import { Text } from "@via-ds/components/typography";
import InfoWizard from "@/components/infoWizard/InfoWizard";
import BuildNotesToggle from "@/components/shell/BuildNotesToggle";
import ChatWidget from "@/components/shell/ChatWidget";
import ClearDemo from "@/components/shell/ClearDemo";
import FeedsBanner from "@/components/shell/FeedsBanner";
import Tip from "@/components/Tip";
import { BuildNote } from "@/lib/buildNotes";
import { talkTrackFor } from "@/lib/const/talkTrack";
import { NAV } from "@/lib/const/content";
import { FACE, faceApplications } from "@/lib/const/face";
import styles from "./Shell.module.css";

const MATCH = {
  introduction: (p) => p === "/",
  portfolio: (p) => p.startsWith("/portfolio"),
  studio: (p) => p.startsWith("/studio"),
  agents: (p) => p.startsWith("/agents"),
  settlement: (p) => p.startsWith("/settlement"),
  operations: (p) => p.startsWith("/operations") || p.startsWith("/ops"),
  conclusion: (p) => p.startsWith("/conclusion"),
};
// The menu's order and its applications come from lib/const/face.js: "customers" stands for the group.

// The menu starts hidden: the pages get the full width, and a "☰ Menu" button in the top bar reveals it.
// Whether a viewer has opened it is a per-tab convenience, kept in sessionStorage so a reload keeps it and a new visit
// starts hidden again; never relied on.
const MENU_KEY = "sideNavOpen";
function readMenuOpen() {
  try {
    return sessionStorage.getItem(MENU_KEY) === "1";
  } catch {
    return false;
  }
}
function writeMenuOpen(open) {
  try {
    sessionStorage.setItem(MENU_KEY, open ? "1" : "0");
  } catch {
    // blocked storage: the menu still opens and hides for this visit
  }
}

export default function Shell({ nav, children }) {
  const pathname = usePathname() || "/";
  const applications = faceApplications(nav?.applications);
  const count = nav?.operational_exceptions || 0;
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => setMenuOpen(readMenuOpen()), []);
  const setMenu = (open) => {
    setMenuOpen(open);
    writeMenuOpen(open);
  };
  const item = (id) => NAV.items.find((i) => i.id === id);

  // the landing page is full screen: no menu, no top bar, no assistant
  if (pathname === "/") return <div className={styles.landing}>{children}</div>;

  const navItem = (it) => (
    <SideNavItem key={it.id} id={it.id} textValue={it.label} href={it.href} isCurrent={MATCH[it.id](pathname)}>
      <span className={styles.itemLabel}>
        {it.label}
        {it.id === "operations" && count > 0 && (
          <Badge variant="warning" title="Operational exceptions">{count}</Badge>
        )}
      </span>
    </SideNavItem>
  );

  return (
    <>
    <AppLayout className={styles.layout}>
      {/* a hidden menu is a slot left out: VIA's `showSideNav` flag is not read by SideNav in 0.9.2 */}
      {menuOpen && <SideNav slot="sidenav">
        <PrimarySideNav aria-label="Console navigation" defaultExpandedKeys={[NAV.customers.id]}>
          <SideNavHeader>
            <div className={styles.headerRow}>
              <Link href="/customers" className={styles.brand}>
                {NAV.header}<span className={styles.brandSub}>{NAV.headerSub}</span>
              </Link>
              <Button size="small" variant="tertiary" aria-label={NAV.collapse} onPress={() => setMenu(false)} id="menu-hide">«</Button>
            </div>
          </SideNavHeader>
          {FACE.nav.map((id) => {
            if (id !== NAV.customers.id) return item(id) ? navItem(item(id)) : null;
            // Customers and apps: a link to /customers and a group of the applications the face shows; the expand
            // button is VIA's own.
            return (
              <SideNavSection key={id} id={NAV.customers.id} textValue={NAV.customers.label}>
                <SideNavSectionHeader>
                  <Link href={NAV.customers.href} className={styles.sectionLink}>{NAV.customers.label}</Link>
                </SideNavSectionHeader>
                {applications.map((a) => (
                  <SideNavItem
                    key={a.application_id}
                    id={a.application_id}
                    textValue={a.name}
                    href={`/app/${a.application_id}`}
                    isCurrent={pathname.startsWith(`/app/${a.application_id}`)}
                  >
                    <span className={styles.appItem}>
                      {a.name}
                      <span className={styles.appSub}>
                        {a.organisation}
                        {a.partner ? ` · via ${a.partner}` : ""}
                      </span>
                    </span>
                  </SideNavItem>
                ))}
              </SideNavSection>
            );
          })}
        </PrimarySideNav>
      </SideNav>}

      <TopNav slot="topnav">
        <div slot={TopNavSlot.Resources} className={styles.topbar}>
          {/* the menu starts hidden: this button, always in the top bar, reveals it (and hides it again) */}
          <Button size="small" variant="secondary" onPress={() => setMenu(!menuOpen)} id="menu-toggle"
            aria-label={menuOpen ? NAV.collapse : NAV.expand} aria-expanded={menuOpen}>
            ☰ Menu
          </Button>
          {menuOpen && <ClearDemo />}
          <BuildNote keep>Simulated: subscribers, source systems and event traffic are synthetic.</BuildNote>
          {/* a div: the ⓘ renders divs, which a <p> (VIA Text) cannot hold */}
          <div className={styles.odl}>
            MongoDB operational data layer · deployment-open <Tip k="deployment_open" />
          </div>
          {nav && <FeedsBanner />}
          {!nav && <Text className={styles.offline}>Backend unavailable: start it with make dashboard.</Text>}
        </div>
        <TopNavUtilities>
          <BuildNotesToggle />
          <InfoWizard sections={talkTrackFor(pathname)} />
        </TopNavUtilities>
      </TopNav>

      <main slot="content" className={styles.content}>
        {children}
      </main>
    </AppLayout>
    {/* outside the content slot: fixed bottom-right, over every page (useSearchParams needs a Suspense boundary) */}
    {/* absent on the landing (above) and on the Conclusion: it follows the user across the rest of the console */}
    {pathname !== "/conclusion" && (
      <Suspense fallback={null}>
        <ChatWidget />
      </Suspense>
    )}
    </>
  );
}
