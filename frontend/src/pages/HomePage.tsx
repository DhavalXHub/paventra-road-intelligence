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

export default function HomePage() {
  const { data: policy } = usePrivacyPolicy();
  // Until the server has answered, show the neutral (no-detection) wording: never claim a model that may be off.
  const policyLoaded = policy !== undefined;
  const modelEnabled = policy?.model_enabled ?? false;
  return (
    <div className="min-h-screen bg-[#fafaf8] text-stone-900 flex flex-col font-sans">
      <PublicHeader current="home" />

      <main className="flex-1">
        {/* ─── 1. HERO SECTION ─── */}
        <section className="relative overflow-hidden pt-12 pb-20 md:pt-16 md:pb-28 border-b border-stone-200">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-12 lg:gap-8 items-center">
              {/* Hero Left Content */}
              <div className="lg:col-span-7 space-y-6">
                {/* Civic Positioning Badge */}
                <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-stone-100 border border-stone-200 text-xs font-semibold text-stone-700">
                  <span className="w-2 h-2 rounded-full bg-[#14462a]" />
                  <span>Open Civic Road Intelligence Platform</span>
                </div>

                {/* Primary Headline */}
                <h1 className="text-4xl sm:text-5xl lg:text-[3.25rem] font-bold text-stone-900 tracking-tight leading-[1.12]">
                  Making road damage visible.{' '}
                  <span className="text-[#14462a]">Getting repairs moving.</span>
                </h1>

                {/* Plain Language Subtitle */}
                <p className="text-base sm:text-lg text-stone-600 max-w-2xl leading-relaxed">
                  {modelEnabled
                    ? 'Paventra connects citizens, Computer Vision road distress detection, and municipal maintenance teams. '
                    : 'Paventra connects citizens and municipal maintenance teams. '}
                  Pin potholes with ride-hailing precision, receive transparent
                  status updates, and follow every fix from citizen upload to verified repair.
                </p>

                {/* Dual Action CTAs */}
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

                {/* Assurance & Governance Pill */}
                <div className="flex flex-wrap items-center gap-4 pt-4 text-xs text-stone-500">
                  <div className="flex items-center gap-1.5">
                    <ShieldCheck className="w-4 h-4 text-[#14462a]" />
                    <span>Real-time GPS pin precision</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <CheckCircle2 className="w-4 h-4 text-[#14462a]" />
                    <span>Photo-verified after-repair proof</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Cpu className="w-4 h-4 text-[#14462a]" />
                    <span>
                      {modelEnabled
                        ? 'RDD2022 AI distress detection'
                        : 'Coordinator review + explainable fuzzy priority scoring'}
                    </span>
                  </div>
                </div>
                {policyLoaded && !modelEnabled && (
                  <p className="flex items-start gap-1.5 text-xs text-stone-500 max-w-2xl">
                    <Info className="w-3.5 h-3.5 mt-0.5 flex-shrink-0 text-stone-400" aria-hidden="true" />
                    <span>
                      Demo deployment with synthetic data. Automatic photo detection runs in the private
                      build; here a coordinator reviews every report.
                    </span>
                  </p>
                )}
              </div>

              {/* Hero Right Visual: Mode-Aware Workflow Showcase Card */}
              <div className="lg:col-span-5 relative">
                <div className="relative mx-auto max-w-md lg:max-w-none bg-white rounded-2xl border border-stone-200 shadow-xl overflow-hidden">
                  {/* Mockup Header Bar */}
                  <div className="px-4 py-3 bg-stone-50 border-b border-stone-200 flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <div className="w-2.5 h-2.5 rounded-full bg-red-400 flex-shrink-0" />
                      <div className="w-2.5 h-2.5 rounded-full bg-amber-400 flex-shrink-0" />
                      <div className="w-2.5 h-2.5 rounded-full bg-emerald-400 flex-shrink-0" />
                      <span className="text-xs font-mono text-stone-600 ml-1 font-semibold truncate">
                        {modelEnabled ? 'ILLUSTRATIVE EXAMPLE · LOCAL MODEL' : 'FROM REPORT TO REPAIR'}
                      </span>
                    </div>
                    {modelEnabled && (
                      <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-amber-100 text-amber-800 border border-amber-200 flex-shrink-0">
                        Example Preview
                      </span>
                    )}
                  </div>

                  {modelEnabled ? (
                    <>
                      {/* Illustrative Local-Model Viewport */}
                      <div className="relative h-60 bg-stone-900 overflow-hidden flex items-center justify-center">
                        <div
                          className="absolute inset-0 opacity-40 bg-[radial-gradient(#444_1px,transparent_1px)]"
                          style={{ backgroundSize: '12px 12px' }}
                        />
                        <div className="absolute top-3 left-3 bg-stone-950/90 border border-stone-700 px-2.5 py-1 rounded text-[10px] font-mono text-amber-300">
                          ILLUSTRATIVE EXAMPLE · NOT A LIVE PREDICTION
                        </div>

                        <div className="relative w-44 h-32 rounded-full bg-stone-950/90 border border-stone-800 flex items-center justify-center shadow-inner">
                          <div className="w-28 h-20 rounded-full bg-black/90 blur-[1px]" />
                          <div className="absolute inset-0 border-2 border-dashed border-emerald-400 rounded-lg" />
                          <div className="absolute -top-3 left-2 bg-[#14462a] text-emerald-100 text-[10px] font-mono font-bold px-2 py-0.5 rounded shadow">
                            D40: POTHOLE (SAMPLE)
                          </div>
                        </div>

                        <div className="absolute top-12 right-4 border border-blue-400/80 rounded px-2 py-1 bg-blue-950/40">
                          <span className="text-[9px] font-mono text-blue-300">
                            D10: CRACK (SAMPLE)
                          </span>
                        </div>

                        <div className="absolute bottom-3 left-3 bg-stone-900/90 backdrop-blur-sm border border-stone-700 px-2.5 py-1 rounded text-[11px] text-stone-300 flex items-center gap-1.5 font-mono">
                          <MapPin className="w-3.5 h-3.5 text-emerald-400" />
                          <span>Illustrative corridor coordinates</span>
                        </div>
                      </div>

                      <div className="p-4 bg-white space-y-3">
                        <div className="grid grid-cols-2 gap-3 text-xs border-b border-stone-100 pb-3">
                          <div>
                            <p className="text-[11px] font-medium text-stone-500 uppercase tracking-wider">
                              Sample Category
                            </p>
                            <p className="font-semibold text-stone-900 mt-0.5">
                              Structural Pothole (D40)
                            </p>
                          </div>
                          <div>
                            <p className="text-[11px] font-medium text-stone-500 uppercase tracking-wider">
                              Estimated Severity
                            </p>
                            <p className="font-semibold text-amber-700 mt-0.5">
                              High (2D area estimate)
                            </p>
                          </div>
                        </div>

                        <div>
                          <div className="flex items-center justify-between text-xs mb-1">
                            <span className="font-semibold text-stone-800 flex items-center gap-1">
                              <Flame className="w-3.5 h-3.5 text-orange-700" />
                              Mamdani Fuzzy Priority Score
                            </span>
                            <span className="font-mono font-bold text-stone-900">84 / 100</span>
                          </div>
                          <div className="w-full h-2 bg-stone-100 rounded-full overflow-hidden">
                            <div
                              className="h-full bg-gradient-to-r from-amber-500 to-red-500 rounded-full"
                              style={{ width: '84%' }}
                            />
                          </div>
                          <p className="text-[11px] text-stone-500 mt-1">
                            Example score using severity, traffic exposure, unresolved duration &amp; safety hazard.
                          </p>
                        </div>

                        <div className="p-2.5 bg-stone-50 border border-stone-200 rounded-lg text-[11px] text-stone-600 flex items-start gap-2">
                          <ShieldCheck className="w-3.5 h-3.5 text-[#14462a] flex-shrink-0 mt-0.5" />
                          <span>
                            <strong>Illustrative Local Pipeline Preview:</strong> Actual YOLOv8 detections are
                            computed on uploaded photos in the private/local build and verified by a coordinator.
                          </span>
                        </div>
                      </div>
                    </>
                  ) : (
                    <>
                      {/* Public edition: the real workflow, with no invented predictions or scores */}
                      <div className="p-5 bg-white space-y-5">
                        <ol className="space-y-3.5">
                          {[
                            { icon: Camera, title: 'Report', text: 'Photo and map pin, with or without an account.' },
                            { icon: ShieldCheck, title: 'Coordinator review', text: 'Damage type and severity are confirmed by a person.' },
                            { icon: Flame, title: 'Priority score', text: 'A 23-rule fuzzy engine scores 0–100 and shows which rules applied.' },
                            { icon: Navigation, title: 'Repair crew assigned', text: 'Work is tracked from assignment to completion.' },
                            { icon: CheckCircle2, title: 'Verified fix', text: 'Photo proof is checked; the citizen sees it by tracking code.' },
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
                    </>
                  )}
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* ─── 2. HOW IT WORKS (TRUST & PROCESS) ─── */}
        <section id="how-it-works" className="py-20 bg-white border-b border-stone-200">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="text-center max-w-2xl mx-auto mb-16">
              <span className="text-xs font-bold text-[#14462a] uppercase tracking-wider">
                Transparent Civic Workflow
              </span>
              <h2 className="text-3xl font-bold text-stone-900 tracking-tight mt-2">
                Three clear steps from road defect to concrete repair
              </h2>
              <p className="text-stone-600 text-sm sm:text-base mt-3">
                No bureaucratic black holes or ignored complaint tickets. Paventra provides an
                auditable pipeline from citizen reporting to crew verification.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-8">
              {/* Step 1 */}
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
                    ? 'Take or upload a clear photo of the pavement damage. YOLOv8 pre-screens the distress type (pothole, transverse, longitudinal, or alligator cracking) and bounding-box area.'
                    : 'Take or upload a clear photo of the pavement damage and pin its location. A coordinator reviews the photo and confirms the damage type and severity.'}
                </p>
              </div>

              {/* Step 2 */}
              <div className="p-6 rounded-2xl bg-[#fafaf8] border border-stone-200 hover:border-stone-300 transition-all space-y-4">
                <div className="w-12 h-12 rounded-xl bg-[#14462a] text-white flex items-center justify-center shadow-sm">
                  <Navigation className="w-6 h-6" />
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-mono font-bold text-[#14462a] bg-stone-200/80 px-2 py-0.5 rounded">
                    STEP 02
                  </span>
                  <h3 className="text-lg font-bold text-stone-900">Pin location like a ride</h3>
                </div>
                <p className="text-sm text-stone-600 leading-relaxed">
                  Our ride-hailing style location picker captures your device GPS with meter accuracy
                  and lets you drag the map to place the fixed pin directly over the pavement fault.
                  Instant reverse-geocoding displays the exact street.
                </p>
              </div>

              {/* Step 3 */}
              <div className="p-6 rounded-2xl bg-[#fafaf8] border border-stone-200 hover:border-stone-300 transition-all space-y-4">
                <div className="w-12 h-12 rounded-xl bg-[#14462a] text-white flex items-center justify-center shadow-sm">
                  <CheckCircle2 className="w-6 h-6" />
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-mono font-bold text-[#14462a] bg-stone-200/80 px-2 py-0.5 rounded">
                    STEP 03
                  </span>
                  <h3 className="text-lg font-bold text-stone-900">Track to verified repair</h3>
                </div>
                <p className="text-sm text-stone-600 leading-relaxed">
                  Receive an immutable tracking reference (e.g. <code>PAV-XXXXXXXX</code>). Follow
                  coordinator verification, crew assignment, and inspect mandatory after-repair
                  photographic proof when the work order is marked resolved.
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* ─── 3. ROAD INTELLIGENCE (ACTUAL IMPLEMENTED CAPABILITIES) ─── */}
        <section id="intelligence" className="py-20 bg-[#fafaf8] border-b border-stone-200">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="text-center max-w-3xl mx-auto mb-16">
              <span className="text-xs font-bold text-[#14462a] uppercase tracking-wider">
                Field-Grounded Architecture
              </span>
              <h2 className="text-3xl font-bold text-stone-900 tracking-tight mt-2">
                Engineered for genuine municipal road infrastructure
              </h2>
              <p className="text-stone-600 text-sm sm:text-base mt-3">
                Paventra combines practical Computer Vision, explainable fuzzy decision science, and
                spatio-temporal clustering to help road authorities triage backlog without black-box
                hallucinations.
              </p>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-6">
              {/* Feature 1: RDD2022 YOLOv8 */}
              <div className="p-6 rounded-xl bg-white border border-stone-200 shadow-sm space-y-3">
                <div className="w-10 h-10 rounded-lg bg-stone-100 flex items-center justify-center text-[#14462a]">
                  <Cpu className="w-5 h-5" />
                </div>
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-base font-bold text-stone-900">
                    RDD2022 YOLOv8 Detection
                  </h3>
                  {!modelEnabled && (
                    <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-amber-100 text-amber-800 border border-amber-200">
                      Local build only
                    </span>
                  )}
                </div>
                <p className="text-xs text-stone-600 leading-relaxed">
                  Pre-trained neural network classifying 4 standard international road distress
                  taxonomies: Longitudinal Cracks (D00), Transverse Cracks (D10), Alligator Cracks
                  (D20), and Potholes (D40){!modelEnabled ? ' (disabled in this public demo; active in the private/local edition)' : ' with 2D geometric area estimations'}.
                </p>
              </div>

              {/* Feature 2: Mamdani Fuzzy Prioritization */}
              <div className="p-6 rounded-xl bg-white border border-stone-200 shadow-sm space-y-3">
                <div className="w-10 h-10 rounded-lg bg-stone-100 flex items-center justify-center text-[#14462a]">
                  <Layers className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-stone-900">
                  Mamdani Fuzzy Prioritization
                </h3>
                <p className="text-xs text-stone-600 leading-relaxed">
                  Evaluates 4 independent variables: physical distress severity, corridor traffic
                  exposure, unresolved wait duration, and safety urgency using <code>scikit-fuzzy</code>{' '}
                  centroid defuzzification with human-auditable rule weights.
                </p>
              </div>

              {/* Feature 3: Spatio-Temporal Duplicate Intelligence */}
              <div className="p-6 rounded-xl bg-white border border-stone-200 shadow-sm space-y-3">
                <div className="w-10 h-10 rounded-lg bg-stone-100 flex items-center justify-center text-[#14462a]">
                  <MapPin className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-stone-900">
                  Duplicate Candidate Detection
                </h3>
                <p className="text-xs text-stone-600 leading-relaxed">
                  Uses Haversine distance buffers and temporal matching windows to flag overlapping
                  citizen complaints and consolidate recurring survey observations into single
                  repair cases.
                </p>
              </div>

              {/* Feature 4: Automated Video Survey Ingestion */}
              <div className="p-6 rounded-xl bg-white border border-stone-200 shadow-sm space-y-3">
                <div className="w-10 h-10 rounded-lg bg-stone-100 flex items-center justify-center text-[#14462a]">
                  <Camera className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-stone-900">
                  Survey Video Inspection
                </h3>
                <p className="text-xs text-stone-600 leading-relaxed">
                  Processes municipal survey videos with configurable frame sampling, synchronized
                  GPX/NMEA telemetry linking, and consecutive-frame duplicate suppression so one
                  defect never creates 50 tickets.
                </p>
              </div>

              {/* Feature 5: Big Data Batch Analytics */}
              <div className="p-6 rounded-xl bg-white border border-stone-200 shadow-sm space-y-3">
                <div className="w-10 h-10 rounded-lg bg-stone-100 flex items-center justify-center text-[#14462a]">
                  <BarChart3 className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-stone-900">
                  Spatial Hotspot Analytics
                </h3>
                <p className="text-xs text-stone-600 leading-relaxed">
                  Aggregates city-wide road distress by 0.01° spatial grids (~1.1 km), cross-tabs
                  distress category matrices, and computes mean repair turnaround durations with
                  mathematical parity verification.
                </p>
              </div>

              {/* Feature 6: Human-in-the-Loop Safeguards */}
              <div className="p-6 rounded-xl bg-white border border-stone-200 shadow-sm space-y-3">
                <div className="w-10 h-10 rounded-lg bg-stone-100 flex items-center justify-center text-[#14462a]">
                  <ShieldCheck className="w-5 h-5" />
                </div>
                <h3 className="text-base font-bold text-stone-900">
                  Compulsory Field Verification
                </h3>
                <p className="text-xs text-stone-600 leading-relaxed">
                  Strict protocol: Automated AI estimates never authorize municipal budgets alone.
                  Coordinators verify severity on site, and repair teams must upload photographic
                  proof of the repaired road surface.
                </p>
              </div>

              {/* Feature 7: Hotspots */}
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

              {/* Feature 8: Copilot */}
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

        {/* ─── 4. REPAIR LIFECYCLE (THE 7 STAGES) ─── */}
        <section id="lifecycle" className="py-20 bg-white border-b border-stone-200">
          <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
            <div className="text-center max-w-2xl mx-auto mb-16">
              <span className="text-xs font-bold text-[#14462a] uppercase tracking-wider">
                Full Accountability Chain
              </span>
              <h2 className="text-3xl font-bold text-stone-900 tracking-tight mt-2">
                The 7-stage road repair lifecycle
              </h2>
              <p className="text-stone-600 text-sm mt-3">
                Every report follows a verifiable state machine. Skipped steps are strictly rejected
                by backend policy.
              </p>
            </div>

            {/* Step-by-Step Flow */}
            <div className="relative">
              <div className="hidden lg:block absolute top-1/2 left-0 right-0 h-0.5 bg-stone-200 -translate-y-1/2 z-0" />
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-4 relative z-10">
                {[
                  {
                    step: '01',
                    title: 'Submitted',
                    desc: 'Citizen or survey vehicle uploads image with GPS coordinates.',
                    badge: 'bg-stone-100 text-stone-700',
                  },
                  {
                    step: '02',
                    title: 'Under Review',
                    desc: 'Municipal coordinator triages duplicate matches and confirms the damage type and severity.',
                    badge: 'bg-amber-100 text-amber-800',
                  },
                  {
                    step: '03',
                    title: 'Verified',
                    desc: 'Official severity confirmed; fuzzy priority recalculated dynamically.',
                    badge: 'bg-blue-100 text-blue-800',
                  },
                  {
                    step: '04',
                    title: 'Assigned',
                    desc: 'Dispatched to specialized repair crew with target completion date.',
                    badge: 'bg-violet-100 text-violet-800',
                  },
                  {
                    step: '05',
                    title: 'In Progress',
                    desc: 'Repair team arrives on site and logs asphalt/patch commencement.',
                    badge: 'bg-cyan-100 text-cyan-800',
                  },
                  {
                    step: '06',
                    title: 'Verification',
                    desc: 'Crew uploads mandatory after-repair completion photo.',
                    badge: 'bg-orange-100 text-orange-800',
                  },
                  {
                    step: '07',
                    title: 'Resolved',
                    desc: 'Coordinator approves photo quality; audit record logged.',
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

        {/* ─── 5. FINAL CALL TO ACTION ─── */}
        <section className="py-20 bg-[#14462a] text-white">
          <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 text-center space-y-6">
            <h2 className="text-3xl sm:text-4xl font-bold tracking-tight text-white">
              Ready to report road damage in your community?
            </h2>
            <p className="text-emerald-100/90 text-sm sm:text-base max-w-xl mx-auto leading-relaxed">
              Help keep streets safe and durable. Submit a photograph with precision location in
              under 60 seconds, or check the progress of an existing public work order.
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

      {/* ─── 6. FOOTER ─── */}
      <footer className="bg-stone-900 text-stone-400 text-xs border-t border-stone-800 py-12">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-8 mb-8 pb-8 border-b border-stone-800">
            {/* Brand Col */}
            <div className="md:col-span-2 space-y-3">
              <div className="flex items-center gap-2">
                <div className="w-7 h-7 rounded-lg bg-[#14462a] flex items-center justify-center text-white">
                  <MapPin className="w-4 h-4" />
                </div>
                <span className="font-bold text-white text-base tracking-tight">Paventra</span>
              </div>
              <p className="text-stone-400 text-xs max-w-md leading-relaxed">
                Open civic road distress intelligence and repair tracking platform. Dedicated to
                transparent road maintenance, automated distress assessment, and verifiable municipal
                work orders.
              </p>
              <p className="text-stone-400 text-[11px]">
                Independent civic technology platform. Not operated by or officially affiliated with
                any governmental department.
              </p>
            </div>

            {/* Quick Links */}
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

            {/* Operations Links */}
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
              © {new Date().getFullYear()} Paventra Civic Infrastructure. Demo availability depends on host status;{' '}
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
