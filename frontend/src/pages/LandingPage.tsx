import { Link } from "react-router-dom";

const HERO_IMAGE =
  "https://images.unsplash.com/photo-1586528116311-ad8dd3c8310d?auto=format&fit=crop&w=2400&q=80";

export function LandingPage() {
  return (
    <div className="min-h-screen">
      {/* One composition: brand, headline, support, CTA, full-bleed image */}
      <section className="relative min-h-[100svh] overflow-hidden">
        <div
          className="absolute inset-0 bg-cover bg-center"
          style={{ backgroundImage: `url(${HERO_IMAGE})` }}
          role="img"
          aria-label="Warehouse aisle with inventory ready for replenishment"
        />
        <div className="absolute inset-0 bg-gradient-to-r from-ink/88 via-ink/72 to-ink/35" />

        <div className="relative z-10 mx-auto flex min-h-[100svh] max-w-6xl flex-col justify-end px-5 pb-16 pt-10 md:justify-center md:px-8 md:pb-24">
          <p className="animate-rise font-display text-4xl font-extrabold tracking-tight text-fog md:text-6xl lg:text-7xl">
            Inventra
          </p>
          <h1 className="animate-rise-delay mt-5 max-w-xl font-display text-2xl font-bold leading-tight text-fog md:text-4xl">
            Know what to reorder before the shelf goes empty.
          </h1>
          <p className="animate-rise-delay-2 mt-4 max-w-md text-base leading-relaxed text-fog/85 md:text-lg">
            A calm daily plan for store demand, stock risk, and replenishment —
            written for planners, not dashboards.
          </p>
          <div className="animate-rise-delay-2 mt-8 flex flex-wrap items-center gap-4">
            <Link
              to="/today"
              className="inline-flex items-center justify-center rounded-md bg-fog px-6 py-3 text-sm font-semibold text-ink transition duration-300 hover:bg-mist"
            >
              Open today’s plan
            </Link>
            <a
              href="#how-it-helps"
              className="text-sm font-medium text-fog/90 underline-offset-4 transition hover:underline"
            >
              See how it helps
            </a>
          </div>
        </div>
      </section>

      <section
        id="how-it-helps"
        className="mx-auto max-w-6xl px-5 py-20 md:px-8 md:py-28"
      >
        <h2 className="font-display text-3xl font-bold text-ink md:text-4xl">
          Built around one job: act with confidence today.
        </h2>
        <p className="mt-4 max-w-2xl text-lg leading-relaxed text-ink-soft">
          Inventra turns your latest demand and inventory picture into a short
          list of actions. Start with what needs attention, check the outlook,
          then read the plain-English reason.
        </p>

        <div className="mt-14 grid gap-10 md:grid-cols-3 md:gap-12">
          <div>
            <p className="font-display text-xl font-bold text-sea">Today</p>
            <p className="mt-3 text-base leading-relaxed text-ink-soft">
              See which product–store pairs need a reorder, how urgent they are,
              and how many units to place.
            </p>
          </div>
          <div>
            <p className="font-display text-xl font-bold text-sea">Outlook</p>
            <p className="mt-3 text-base leading-relaxed text-ink-soft">
              Compare the next week’s demand against what you have on hand —
              without drowning in charts.
            </p>
          </div>
          <div>
            <p className="font-display text-xl font-bold text-sea">Why</p>
            <p className="mt-3 text-base leading-relaxed text-ink-soft">
              Read a short explanation when demand shifted, so you can defend
              the order to your team.
            </p>
          </div>
        </div>

        <div className="mt-16">
          <Link
            to="/today"
            className="inline-flex rounded-md bg-sea px-6 py-3 text-sm font-semibold text-fog transition duration-300 hover:bg-sea-bright"
          >
            Go to today’s plan
          </Link>
        </div>
      </section>
    </div>
  );
}
