import { useLocation, useNavigate } from "react-router-dom";
import { useLive } from "../state/live";
import { useMe } from "../state/me";

export const NAV = [
  { key: "1", name: "TODAY", path: "/", title: "Today: watchlist, signals, results this week" },
  { key: "2", name: "COS", path: "/companies", title: "Companies screener: listed pharma groups" },
  { key: "v", name: "VS", path: "/compare", title: "Compare corporate groups side by side" },
  { key: "t", name: "TRENDS", path: "/trends", title: "Any metric over time: charts, comparisons, timeline" },
  { key: "c", name: "CHANGES", path: "/changes", title: "What changed this week, month or year" },
  { key: "d", name: "DASH", path: "/dash", title: "Your pinned charts" },
  { key: "3", name: "MKT", path: "/market", title: "Market structure monitor" },
  { key: "4", name: "REG", path: "/reg", title: "Government & regulatory desk" },
  { key: "5", name: "PIPE", path: "/pipeline", title: "Approvals, SEC recommendations, clinical trials" },
  { key: "u", name: "CLIFF", path: "/cliff", title: "US patent cliff: generic opportunities and Indian ANDA holders" },
  { key: "6", name: "SCRN", path: "/screener", title: "Product screener" },
  { key: "7", name: "MOL", path: "/molecules", title: "Molecules / salts" },
  { key: "8", name: "FDC", path: "/fdc", title: "Salt combinations & price spreads" },
  { key: "9", name: "GRP", path: "/groups", title: "All companies & groups, market share" },
  { key: "0", name: "EQ", path: "/equities", title: "Listed pharma equities" },
  { key: "n", name: "NEWS", path: "/news", title: "News wire" },
  { key: "s", name: "SHELF", path: "/shelf", title: "Inventory compliance check" },
  { key: "f", name: "FEED", path: "/feeds", title: "Data feeds & methodology" },
  { key: "w", name: "WATCH", path: "/watch", title: "Watchlist" },
  { key: "a", name: "ALERT", path: "/alerts", title: "Alert subscriptions & inbox" },
  { key: "b", name: "BOOKS", path: "/books", title: "Monthly Excel books (owner only)" },
  { key: "i", name: "ABOUT", path: "/about", title: "How PharmaLens works: feeds, timed jobs, data depth" },
];

export function NavRail() {
  const nav = useNavigate();
  const loc = useLocation();
  const unseen = useLive((s) => s.unseen);
  const { owner } = useMe();
  const active = (p: string) => (p === "/" ? loc.pathname === "/" : loc.pathname.startsWith(p));
  return (
    <nav className="rail">
      {NAV.filter((it) => owner || !["/alerts", "/books"].includes(it.path)).map((it) => (
        <div key={it.path} title={it.title} className={"rail-item" + (active(it.path) ? " active" : "")} onClick={() => nav(it.path)}>
          <span className="rail-key">{it.key.toUpperCase()}</span>
          <span className="rail-name">{it.name}</span>
          {it.name === "TODAY" && unseen > 0 && <span className="rail-dot">{unseen > 99 ? "99+" : unseen}</span>}
        </div>
      ))}
    </nav>
  );
}
