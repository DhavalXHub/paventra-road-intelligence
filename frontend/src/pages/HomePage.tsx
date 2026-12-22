import React from 'react';
import { Link } from 'react-router-dom';
import {
  Camera,
  MapPin,
  Search,
  CheckCircle2,
  ArrowRight,
  ShieldCheck,
  Cpu,
  BarChart3,
  Layers,
  Navigation,
  Flame,
  Info,
  Sparkles,
} from 'lucide-react';
import { PublicHeader } from '../components/PublicHeader';
import { usePrivacyPolicy } from '../lib/usePrivacyPolicy';
import { CURRENT_YEAR } from '../lib/site';

export default function HomePage() {
  const { data: policy } = usePrivacyPolicy();
  // Until the server has answered, show the neutral (no-detection) wording: never claim a model that may be off.
  const policyLoaded = policy !== undefined;
  const modelEnabled = policy?.model_enabled ?? false;
  return (
    <div className="min-h-screen bg-[#fafaf8] text-stone-900 flex flex-col font-sans">
      <PublicHeader current="home" />

      <main className="flex-1">
        <section className="relative overflow-hidden pt-12 pb-20 md:pt-16 md:pb-28 border-b border-stone-200">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-12 lg:gap-8 items-center">
              <div className="lg:col-span-7 space-y-6">
                <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-stone-100 border border-stone-200 text-xs font-semibold text-stone-700">
                  <span className="w-2 h-2 rounded-full bg-[#14462a]" />
                  <span>Open-source road reporting</span>
                </div>

                <h1 className="text-4xl sm:text-5xl lg:text-[3.25rem] font-bold text-stone-900 tracking-tight leading-[1.12]">
                  Making road damage visible.{' '}
                  <span className="text-[#14462a]">Getting repairs moving.</span>
                </h1>

                <p className="text-base sm:text-lg text-stone-600 max-w-2xl leading-relaxed">
                  {modelEnabled
                    ? 'Paventra lets people report potholes and cracks with a photo and a map pin. A model suggests the damage type. '
                    : 'Paventra lets people report potholes and cracks with a photo and a map pin. '}
                  A coordinator confirms each report, a repair crew fixes it, and you can follow every step with your reference number.
                </p>

                <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3.5 pt-2">
                  <Link
                    to="/report"
                    className="inline-flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl bg-[#14462a] text-white text-sm font-semibold hover:bg-[#0f3620] active:scale-98 shadow-sm transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 focus-visible:ring-[#14462a]"
                  >
                    <Camera className="w-4 h-4" />
                    <span>Report road damage</span>
                    <ArrowRight className="w-4 h-4 ml-0.5" />
                  </Link>

                  <Link
                    to="/track"
                    className="inline-flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl bg-white border border-stone-300 text-stone-700 text-sm font-semibold hover:bg-stone-50 hover:border-stone-400 active:scale-98 shadow-sm transition-all"
                  >
                    <Search className="w-4 h-4 text-stone-500" />
                    <span>Track a report</span>
                  </Link>
                </div>

                <div className="flex flex-wrap items-center gap-4 pt-4 text-xs text-stone-500">
                  <div className="flex items-center gap-1.5">
                    <ShieldCheck className="w-4 h-4 text-[#14462a]" />
                    <span>Pin the exact spot on a map</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <CheckCircle2 className="w-4 h-4 text-[#14462a]" />
                    <span>Photo proof when the repair is done</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Cpu className="w-4 h-4 text-[#14462a]" />
                    <span>
                      {modelEnabled
                        ? 'Damage type suggested by a YOLOv8 model'
                        : 'A coordinator reviews every report'}
                    </span>
                  </div>
                </div>
                {policyLoaded && !modelEnabled && (
                  <p className="flex items-start gap-1.5 text-xs text-stone-500 max-w-2xl">
                    <Info className="w-3.5 h-3.5 mt-0.5 flex-shrink-0 text-stone-400" aria-hidden="true" />
                    <span>
                      This is a demo with sample data. Automatic photo detection runs in the private build; here a coordinator reviews every report.
                    </span>
                  </p>
                )}
              </div>

              <div className="lg:col-span-5 relative">
                <div className="relative mx-auto max-w-md lg:max-w-none bg-white rounded-2xl border border-stone-200 shadow-xl overflow-hidden">
                  <div className="px-4 py-3 bg-stone-50 border-b border-stone-200">
                    <span className="text-xs font-semibold uppercase tracking-wider text-stone-600">From report to repair</span>
                  </div>

                      <div className="p-5 bg-white space-y-5">
                        <ol className="space-y-3.5">
                          {[
                            { icon: Camera, title: 'Report', text: modelEnabled ? 'Photo and map pin. A model suggests the damage type.' : 'Photo and map pin, with or without an account.' },
                            { icon: ShieldCheck, title: 'Coordinator review', text: 'A person confirms the damage type and severity.' },
                            { icon: Flame, title: 'Priority score', text: 'A 23-rule fuzzy engine scores 0–100 and shows which rules applied.' },
                            { icon: Navigation, title: 'Repair crew assigned', text: 'Work is tracked from assignment to completion.' },
                            { icon: CheckCircle2, title: 'Verified fix', text: 'The photo proof is checked, and the citizen can see it with the tracking code.' },
                          ].map((s, i) => (
                            <li key={s.title} className="flex items-start gap-3">
                              <span className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-lg bg-[#14462a]/10 text-[#14462a]">
                                <s.icon className="h-4 w-4" aria-hidden="true" />
                              </span>
                              <span className="text-sm leading-snug">
                                <span className="font-semibold text-stone-900">{i + 1}. {s.title}</span>
                                <span className="block text-xs text-stone-600">{s.text}</span>
                              </span>
                            </li>
                          ))}
                        </ol>
                        <div className="border-t border-stone-100 pt-4">
                          <p className="text-[11px] font-medium uppercase tracking-wider text-stone-500">Priority tiers</p>
                          <div className="mt-2 flex flex-wrap gap-1.5 text-[11px] font-semibold">
                            <span className="rounded bg-emerald-50 px-2 py-0.5 text-emerald-800">Low &lt; 25</span>
                            <span className="rounded bg-lime-50 px-2 py-0.5 text-lime-800">Medium 25–50</span>
                            <span className="rounded bg-yellow-50 px-2 py-0.5 text-yellow-800">Med-High 50–70</span>
                            <span className="rounded bg-orange-50 px-2 py-0.5 text-orange-800">High 70–85</span>
                            <span className="rounded bg-red-50 px-2 py-0.5 text-red-800">Critical 85+</span>
                          </div>
                          <p className="mt-2 text-[11px] text-stone-500">
                            Nearby open reports (3 or more within 150 m) are grouped as hotspots on the coordinator map.
                          </p>
                        </div>
                      </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section id="how-it-works" className="py-20 bg-white border-b border-stone-200">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="text-center max-w-2xl mx-auto mb-16">
              <span className="text-xs font-bold text-[#14462a] uppercase tracking-wider">
                How it works
              </span>
              <h2 className="text-3xl font-bold text-stone-900 tracking-tight mt-2">
                From photo to finished repair in three steps
              </h2>
              <p className="text-stone-600 text-sm sm:text-base mt-3">
                Every report gets a reference number and a visible status, so you are never left wondering what happened.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-8">
              <div className="p-6 rounded-2xl bg-[#fafaf8] border border-stone-200 hover:border-stone-300 transition-all space-y-4">
                <div className="w-12 h-12 rounded-xl bg-[#14462a] text-white flex items-center justify-center shadow-sm">
                  <Camera className="w-6 h-6" />
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-mono font-bold text-[#14462a] bg-stone-200/80 px-2 py-0.5 rounded">
                    STEP 01
                  </span>
                  <h3 className="text-lg font-bold text-stone-900">Capture the defect</h3>
                </div>
                <p className="text-sm text-stone-600 leading-relaxed">
                  {modelEnabled
                    ? 'Take or upload a photo of the damage. The model suggests the type (pothole, longitudinal crack, transverse crack or alligator cracking) and outlines it.'
                    : 'Take or upload a photo of the damage and pin its location. A coordinator reviews the photo and confirms the damage type and severity.'}
                </p>
              </div>

              <div className="p-6 rounded-2xl bg-[#fafaf8] border border-stone-200 hover:border-stone-300 transition-all space-y-4">
                <div className="w-12 h-12 rounded-xl bg-[#14462a] text-white flex items-center justify-center shadow-sm">
                  <Navigation className="w-6 h-6" />
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-mono font-bold text-[#14462a] bg-stone-200/80 px-2 py-0.5 rounded">
                    STEP 02
                  </span>
                  <h3 className="text-lg font-bold text-stone-900">Pin the location</h3>
                </div>
                <p className="text-sm text-stone-600 leading-relaxed">
                  Use your phone's GPS, then drag the map so the pin sits on the damage. The street name fills in automatically.
                </p>
              </div>

              <div className="p-6 rounded-2xl bg-[#fafaf8] border border-stone-200 hover:border-stone-300 transition-all space-y-4">
                <div className="w-12 h-12 rounded-xl bg-[#14462a] text-white flex items-center justify-center shadow-sm">
                  <CheckCircle2 className="w-6 h-6" />
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-mono font-bold text-[#14462a] bg-stone-200/80 px-2 py-0.5 rounded">
                    STEP 03
                  </span>
                  <h3 className="text-lg font-bold text-stone-900">Follow the repair</h3>
                </div>
                <p className="text-sm text-stone-600 leading-relaxed">
                  You get a reference such as <code>PAV-XXXXXXXX</code>. Use it to see when the report is verified, when a crew is assigned, and the photo taken after the repair.
                </p>
              </div>
            </div>
          </div>
        </section>

        <section id="intelligence" className="py-20 bg-[#fafaf8] border-b border-stone-200">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="text-center max-w-3xl mx-auto mb-16">
              <span className="text-xs font-bold text-[#14462a] uppercase tracking-wider">
                What it does
              </span>
              <h2 className="text-3xl font-bold text-stone-900 tracking-tight mt-2">
                Built for the people who fix roads
              </h2>
              <p className="text-stone-600 text-sm sm:text-base mt-3">
                Photo-based damage detection, a priority score you can read, duplicate matching and map clustering that helps crews plan their rounds.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-6">
              <div className="p-6 rounded-xl bg-white border border-stone-200 shadow-sm space-y-3">
                <div className="w-10 h-10 rounded-lg bg-stone-100 flex items-center justify-center text-[#14462a]">
                  <Cpu className="w-5 h-5" />
                </div>
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-base font-bold text-stone-900">
                    Damage detection
                  </h3>
                  {!modelEnabled && (
                    <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-amber-100 text-amber-800 border border-amber-200">
                      Local build only
                    </span>
                  )}
                </div>
                <p className="text-xs text-stone-600 leading-relaxed">
                  A YOLOv8 model trained on the RDD2022 dataset recognises longitudinal cracks (D00), transverse cracks (D10), alligator cracks (D20) and potholes (D40){!modelEnabled ? ' (off in this public demo, on in the private build)' : ' and estimates how much of the photo they cover'}.
                </p>
              </div>

              <div className="p-6 rounded-xl bg-white border border-stone-200 shadow-sm space-y-3">
                <div className="w-10 h-10 rounded-lg bg-stone-100 flex items-center justify-center text-[#14462a]">
                  <Layers className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-stone-900">
                  A priority score you can read
                </h3>
                <p className="text-xs text-stone-600 leading-relaxed">
                  Combines damage severity, traffic exposure, waiting time and safety risk into one score. The rules are written with <code>scikit-fuzzy</code>{' '}
                  and can be read and checked by a coordinator.
                </p>
              </div>

              <div className="p-6 rounded-xl bg-white border border-stone-200 shadow-sm space-y-3">
                <div className="w-10 h-10 rounded-lg bg-stone-100 flex items-center justify-center text-[#14462a]">
                  <MapPin className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-stone-900">
                  Duplicate matching
                </h3>
                <p className="text-xs text-stone-600 leading-relaxed">
                  Compares location and time to flag reports that probably describe the same damage, so a crew is sent only once.
                </p>
              </div>

              <div className="p-6 rounded-xl bg-white border border-stone-200 shadow-sm space-y-3">
                <div className="w-10 h-10 rounded-lg bg-stone-100 flex items-center justify-center text-[#14462a]">
                  <Camera className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-stone-900">
                  Survey Video Inspection
                </h3>
                <p className="text-xs text-stone-600 leading-relaxed">
                  Upload a survey video and the app samples frames, matches them to GPS data and skips repeat sightings, so one defect does not become 50 tickets.
                </p>
              </div>

              <div className="p-6 rounded-xl bg-white border border-stone-200 shadow-sm space-y-3">
                <div className="w-10 h-10 rounded-lg bg-stone-100 flex items-center justify-center text-[#14462a]">
                  <BarChart3 className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-stone-900">
                  Area analytics
                </h3>
                <p className="text-xs text-stone-600 leading-relaxed">
                  Groups reports into grid cells of about 1 km, compares damage types and shows how long repairs take on average.
                </p>
              </div>

              <div className="p-6 rounded-xl bg-white border border-stone-200 shadow-sm space-y-3">
                <div className="w-10 h-10 rounded-lg bg-stone-100 flex items-center justify-center text-[#14462a]">
                  <ShieldCheck className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-stone-900">
                  A person always decides
                </h3>
                <p className="text-xs text-stone-600 leading-relaxed">
                  The model only suggests. A coordinator confirms the severity, and a repair crew must upload a photo of the finished repair before a report can be closed.
                </p>
              </div>

              <div className="p-6 rounded-xl bg-white border border-stone-200 shadow-sm space-y-3">
                <div className="w-10 h-10 rounded-lg bg-stone-100 flex items-center justify-center text-[#14462a]">
                  <Flame className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-stone-900">Damage Hotspots</h3>
                <p className="text-xs text-stone-600 leading-relaxed">
                  DBSCAN clustering groups open reports that sit within 150 m of each other and ranks the
                  groups by their combined priority, so crews can fix a whole stretch of road in one visit.
                </p>
              </div>

              <div className="p-6 rounded-xl bg-white border border-stone-200 shadow-sm space-y-3">
                <div className="w-10 h-10 rounded-lg bg-stone-100 flex items-center justify-center text-[#14462a]">
                  <Sparkles className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-stone-900">Maintenance Copilot</h3>
                <p className="text-xs text-stone-600 leading-relaxed">
                  Coordinators ask questions in plain language. Guideline answers cite their sources;
                  questions such as &ldquo;how many reports are open?&rdquo; are counted straight from the
                  database. It never sets priority or assigns work.
                </p>
              </div>
            </div>
          </div>
        </section>

        <section id="lifecycle" className="py-20 bg-white border-b border-stone-200">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="text-center max-w-2xl mx-auto mb-16">
              <span className="text-xs font-bold text-[#14462a] uppercase tracking-wider">
                Report lifecycle
              </span>
              <h2 className="text-3xl font-bold text-stone-900 tracking-tight mt-2">
                Seven stages, none skipped
              </h2>
              <p className="text-stone-600 text-sm mt-3">
                A report moves through the same stages every time, and the server rejects any attempt to skip one.
              </p>
            </div>

            <div className="relative">
              <div className="hidden lg:block absolute top-1/2 left-0 right-0 h-0.5 bg-stone-200 -translate-y-1/2 z-0" />
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-4 relative z-10">
                {[
                  {
                    step: '01',
                    title: 'Submitted',
                    desc: 'A citizen or survey vehicle uploads a photo with its GPS position.',
                    badge: 'bg-stone-100 text-stone-700',
                  },
                  {
                    step: '02',
                    title: 'Under Review',
                    desc: 'A coordinator checks for duplicates and confirms the damage type and severity.',
                    badge: 'bg-amber-100 text-amber-800',
                  },
                  {
                    step: '03',
                    title: 'Verified',
                    desc: 'Severity is confirmed and the priority score is recalculated.',
                    badge: 'bg-blue-100 text-blue-800',
                  },
                  {
                    step: '04',
                    title: 'Assigned',
                    desc: 'Sent to a repair crew with a target date.',
                    badge: 'bg-violet-100 text-violet-800',
                  },
                  {
                    step: '05',
                    title: 'In Progress',
                    desc: 'The crew is on site and the work has started.',
                    badge: 'bg-cyan-100 text-cyan-800',
                  },
                  {
                    step: '06',
                    title: 'Verification',
                    desc: 'The crew uploads a photo of the finished repair.',
                    badge: 'bg-orange-100 text-orange-800',
                  },
                  {
                    step: '07',
                    title: 'Resolved',
                    desc: 'A coordinator checks the photo and closes the report.',
                    badge: 'bg-emerald-100 text-emerald-800',
                  },
                ].map((item, idx) => (
                  <div
                    key={idx}
                    className="p-4 rounded-xl bg-[#fafaf8] border border-stone-200 text-center flex flex-col items-center shadow-sm"
                  >
                    <span
                      className={`text-[11px] font-mono font-bold px-2 py-0.5 rounded-full mb-2 ${item.badge}`}
                    >
                      {item.step}
                    </span>
                    <h3 className="text-sm font-bold text-stone-900">{item.title}</h3>
                    <p className="text-[11px] text-stone-500 mt-1 leading-relaxed">{item.desc}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </section>

        <section className="py-20 bg-[#14462a] text-white">
          <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 text-center space-y-6">
            <h2 className="text-3xl sm:text-4xl font-bold tracking-tight text-white">
              Spotted damage on your road?
            </h2>
            <p className="text-emerald-100/90 text-sm sm:text-base max-w-xl mx-auto leading-relaxed">
              Add a photo and a map pin. It takes about a minute, and you get a reference number to follow the repair.
            </p>

            <div className="flex flex-col sm:flex-row items-center justify-center gap-4 pt-4">
              <Link
                to="/report"
                className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-7 py-3.5 rounded-xl bg-white text-[#14462a] text-sm font-semibold hover:bg-stone-100 shadow-md transition-all active:scale-95"
              >
                <Camera className="w-4 h-4" />
                <span>Report road damage now</span>
              </Link>
              <Link
                to="/track"
                className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-7 py-3.5 rounded-xl bg-[#0f3620] border border-emerald-800/80 text-emerald-100 text-sm font-semibold hover:bg-[#0c2a19] transition-all"
              >
                <Search className="w-4 h-4 text-emerald-300" />
                <span>Track an existing report</span>
              </Link>
            </div>
          </div>
        </section>
      </main>

      <footer className="bg-stone-900 text-stone-400 text-xs border-t border-stone-800 py-12">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-8 mb-8 pb-8 border-b border-stone-800">
            <div className="md:col-span-2 space-y-3">
              <div className="flex items-center gap-2">
                <div className="w-7 h-7 rounded-lg bg-[#14462a] flex items-center justify-center text-white">
                  <MapPin className="w-4 h-4" />
                </div>
                <span className="font-bold text-white text-base tracking-tight">Paventra</span>
              </div>
              <p className="text-stone-400 text-xs max-w-md leading-relaxed">
                Open-source software for reporting road damage and tracking its repair.
              </p>
              <p className="text-stone-400 text-[11px]">
                An independent project. It is not run by, or affiliated with, any government department.
              </p>
            </div>

            <div>
              <p className="text-white font-semibold text-xs uppercase tracking-wider mb-3">
                Citizen Access
              </p>
              <ul className="space-y-2">
                <li>
                  <Link to="/report" className="hover:text-white transition-colors">
                    Report road damage
                  </Link>
                </li>
                <li>
                  <Link to="/track" className="hover:text-white transition-colors">
                    Track repair status
                  </Link>
                </li>
                <li>
                  <Link to="/login" className="hover:text-white transition-colors">
                    Citizen sign in
                  </Link>
                </li>
                <li>
                  <Link to="/register" className="hover:text-white transition-colors">
                    Register citizen account
                  </Link>
                </li>
                <li>
                  <Link to="/privacy" className="hover:text-white transition-colors">
                    Privacy &amp; data notice
                  </Link>
                </li>
              </ul>
            </div>

            <div>
              <p className="text-white font-semibold text-xs uppercase tracking-wider mb-3">
                Municipal Operations
              </p>
              <ul className="space-y-2">
                <li>
                  <Link to="/coordinator" className="hover:text-white transition-colors">
                    Coordinator Portal
                  </Link>
                </li>
                <li>
                  <Link to="/coordinator/map" className="hover:text-white transition-colors">
                    Distress Map View
                  </Link>
                </li>
                <li>
                  <Link to="/coordinator/inspections" className="hover:text-white transition-colors">
                    Video Survey Inspections
                  </Link>
                </li>
                <li>
                  <Link to="/team/jobs" className="hover:text-white transition-colors">
                    Repair Crew Portal
                  </Link>
                </li>
              </ul>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row items-center justify-between gap-4 text-stone-400 text-[11px]">
            <p>
              © {CURRENT_YEAR} Paventra. Demo availability depends on host status;{' '}
              <Link to="/privacy" className="underline hover:text-white">Privacy &amp; Data Notice</Link>{' '}
              · <a href="/THIRD_PARTY_NOTICES.txt" target="_blank" rel="noopener noreferrer" className="underline hover:text-white">Third-Party Notices</a>.
            </p>
            <div className="flex items-center gap-2 font-mono">
              <span className="inline-block w-2 h-2 rounded-full bg-emerald-500" />
              <span>
                {modelEnabled
                  ? 'FastAPI · React 19 · YOLOv8 · scikit-fuzzy · Leaflet'
                  : 'FastAPI · React 19 · scikit-fuzzy · DBSCAN · Leaflet (Public Demo)'}
              </span>
            </div>
          </div>
        </div>
      </footer>
    </div>
  );
}
