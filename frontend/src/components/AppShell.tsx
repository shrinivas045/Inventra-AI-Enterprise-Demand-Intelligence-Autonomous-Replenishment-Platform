import { NavLink, Outlet } from "react-router-dom";

const links = [
  { to: "/today", label: "Today" },
  { to: "/outlook", label: "Outlook" },
  { to: "/why", label: "Why" },
  { to: "/demand-trend", label: "Demand Trend" },
  { to: "/suppliers", label: "Suppliers" },
  { to: "/ai-agents", label: "AI Agents" },
];

export function AppShell() {
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 border-b border-line/70 bg-fog/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-4 md:px-8">
          <NavLink to="/" className="font-display text-xl font-bold tracking-tight text-ink">
            Inventra
          </NavLink>
          <nav className="flex flex-wrap items-center gap-1 text-sm font-medium text-ink-soft md:gap-2">
            {links.map((link) => (
              <NavLink
                key={link.to}
                to={link.to}
                className={({ isActive }) =>
                  [
                    "rounded-md px-3 py-2 transition-colors duration-200",
                    isActive
                      ? "bg-ink text-fog"
                      : "hover:bg-mist hover:text-ink",
                  ].join(" ")
                }
              >
                {link.label}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-5 py-8 md:px-8 md:py-10">
        <Outlet />
      </main>
    </div>
  );
}
