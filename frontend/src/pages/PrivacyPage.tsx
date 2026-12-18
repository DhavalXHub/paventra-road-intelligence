import { Link } from 'react-router-dom';
import { ShieldCheck, Lock, MapPin, Camera, Trash2, Server, Clock, AlertTriangle } from 'lucide-react';
import { usePrivacyPolicy } from '../lib/usePrivacyPolicy';
import { PublicHeader } from '../components/PublicHeader';

export default function PrivacyPage() {
  const { data: policy } = usePrivacyPolicy();

  const privatePhotos = policy ? !policy.photos_publicly_accessible : true;
  const modelEnabled = policy?.model_enabled ?? false;
  const retentionDays = policy?.retention_days ?? 365;
  const ttlMinutes = policy?.signed_media_ttl_seconds
    ? Math.round(policy.signed_media_ttl_seconds / 60)
    : null;

  return (
    <div className="min-h-screen bg-[#fafaf8] text-stone-900 flex flex-col">
      <PublicHeader />

      <main className="flex-1 max-w-3xl mx-auto px-4 sm:px-6 py-10 space-y-6">
        <div className="space-y-2">
          <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-semibold">
            <ShieldCheck className="w-3.5 h-3.5" />
            Privacy &amp; Data Notice
          </div>
          <h1 className="text-3xl font-bold tracking-tight text-stone-900">
            How Paventra handles your data
          </h1>
          <p className="text-sm text-stone-600 leading-relaxed">
            This notice describes what this running Paventra instance actually collects, who can see it,
            and how deletion works. Settings below are read live from the server configuration.
          </p>
        </div>

        {policy?.demo_hosted_notice && (
          <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs flex items-start gap-2.5">
            <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5 text-amber-700" />
            <div>
              <p className="font-semibold">Demo Hosting Notice</p>
              <p className="mt-0.5 leading-relaxed">{policy.demo_hosted_notice}</p>
            </div>
          </div>
        )}

        <section className="bg-white border border-stone-200 rounded-xl p-6 space-y-4 shadow-sm">
          <h2 className="text-base font-bold text-stone-900 flex items-center gap-2">
            <Camera className="w-4 h-4 text-[#14462a]" />
            1. What we collect and why
          </h2>
          <ul className="space-y-2.5 text-sm text-stone-700 list-disc pl-5">
            <li>
              <strong>Road damage photos:</strong>{' '}
              {modelEnabled
                ? 'Uploaded to document surface distress and run automated YOLOv8 pre-screening.'
                : 'Uploaded to document surface distress for manual coordinator review (automated YOLOv8 detection is disabled in this public demo and enabled in the private/local edition).'}
              {' '}Please avoid capturing faces, vehicle licence plates, or private property when taking photos.
            </li>
            <li>
              <strong>GPS coordinates &amp; vicinity note:</strong> Collected only when you submit a report so
              repair crews can locate the exact pavement defect and coordinators can detect duplicate reports
              and spatial clusters.
            </li>
            <li>
              <strong>Optional contact email &amp; description:</strong> Used if you choose to register an
              account or associate your email with a report. Guest submissions work without creating an account.
            </li>
            <li>
              <strong>After-repair photos &amp; inspection uploads:</strong> Uploaded by authorized repair crews
              or coordinators to verify completed repairs.
            </li>
            <li>
              <strong>Account credentials:</strong> Passwords are stored exclusively as bcrypt hashes. Plaintext
              passwords are never logged or returned.
            </li>
            <li>
              <strong>Sign in with Google (when offered):</strong> Paventra receives only your name, email address
              and a Google account identifier, and never your Google password. Your Google account is not otherwise
              accessed. You can always use email and password, or no account at all, instead.
            </li>
          </ul>
        </section>

        <section className="bg-white border border-stone-200 rounded-xl p-6 space-y-4 shadow-sm">
          <h2 className="text-base font-bold text-stone-900 flex items-center gap-2">
            <Lock className="w-4 h-4 text-[#14462a]" />
            2. Photo privacy &amp; who can access reports
          </h2>
          <div className="space-y-3 text-sm text-stone-700 leading-relaxed">
            <p>
              <strong>Live photo access setting:</strong>{' '}
              {privatePhotos ? (
                <span className="text-emerald-800 font-medium">
                  Private — direct unauthenticated URLs are disabled. Photos are served only to authorized
                  users or via short-lived signed links
                  {ttlMinutes ? ` (expiring after ~${ttlMinutes} minutes)` : ''}.
                </span>
              ) : (
                <span className="text-amber-800 font-medium">
                  Direct/public URLs are currently enabled on this instance (storage backend:{' '}
                  {policy?.storage_backend ?? 'local'}). Anyone with an image&apos;s exact URL can open it.
                </span>
              )}
            </p>
            <p>
              <strong>Public tracking page (<code>/track/PAV-…</code>):</strong> Displays only the report
              reference, status, damage category, provisional severity, optional vicinity note, and status
              timeline. It does <strong>not</strong> expose exact GPS coordinates, submitter email addresses,
              descriptions, or photos.
            </p>
            <p>
              <strong>Authorized staff:</strong> Coordinators and administrators can review full report details,
              GPS locations, photos, and descriptions. Repair teams can view only jobs assigned to their team.
            </p>
          </div>
        </section>

        <section className="bg-white border border-stone-200 rounded-xl p-6 space-y-4 shadow-sm">
          <h2 className="text-base font-bold text-stone-900 flex items-center gap-2">
            <MapPin className="w-4 h-4 text-[#14462a]" />
            3. Third-party services &amp; AI processing
          </h2>
          <ul className="space-y-2 text-sm text-stone-700 list-disc pl-5">
            <li>
              <strong>Maps &amp; geocoding:</strong> Map tiles load from OpenStreetMap and address lookup uses
              Nominatim, which receive standard browser requests (IP address and viewed map area/coordinates).
            </li>
            <li>
              <strong>YOLOv8 &amp; Fuzzy Engine:</strong>{' '}
              {modelEnabled
                ? 'YOLOv8 detection and Mamdani fuzzy prioritization run locally inside the container. Images are not sent to external computer-vision APIs.'
                : 'Automated YOLOv8 detection (AGPL-3.0) is disabled and omitted in this public deployment (available in the private/local build). Only manual severity triage and the local 23-rule Mamdani Fuzzy Engine run here.'}
            </li>
            <li>
              <strong>AI Copilot (LLM):</strong>{' '}
              {policy?.llm_provider === 'none'
                ? 'Generation is currently switched off (retrieval-only passages).'
                : `Configured provider: ${policy?.llm_provider ?? 'unknown'} (Built with Qwen for non-commercial academic evaluation). `}
              Submitter identity, email addresses, and phone numbers are never sent to any language model.
            </li>
          </ul>
        </section>

        <section className="bg-white border border-stone-200 rounded-xl p-6 space-y-4 shadow-sm">
          <h2 className="text-base font-bold text-stone-900 flex items-center gap-2">
            <Clock className="w-4 h-4 text-[#14462a]" />
            4. Data retention
          </h2>
          <p className="text-sm text-stone-700 leading-relaxed">
            The server is currently configured with a target retention window of{' '}
            <strong>{retentionDays} days</strong> for closed (resolved or rejected) reports.{' '}
            {policy?.retention_policy_approved ? (
              <span>This retention period has been approved by the project owner.</span>
            ) : (
              <span className="text-amber-800">
                Note: This is a recommended default configuration pending final approval by the project owner.
              </span>
            )}{' '}
            Automatic deletion is <strong>disabled</strong>; deletion is performed only by an administrator.
          </p>
        </section>

        <section className="bg-white border border-stone-200 rounded-xl p-6 space-y-4 shadow-sm">
          <h2 className="text-base font-bold text-stone-900 flex items-center gap-2">
            <Trash2 className="w-4 h-4 text-[#14462a]" />
            5. Requesting deletion
          </h2>
          <p className="text-sm text-stone-700 leading-relaxed">
            Authorized administrators can permanently delete a report, removing its database record, related
            assignments, status history, notifications, and stored photographs. Deletion audit logs retain only
            the report reference, file count, timestamp, and optional admin reason — never personal contact
            details, descriptions, or GPS coordinates.
          </p>
          <p className="text-sm text-stone-700">
            To request deletion of a report, share its reference code (<code>PAV-XXXXXXXX</code>){' '}
            {policy?.privacy_contact ? (
              <>
                with <strong>{policy.privacy_contact}</strong>.
              </>
            ) : (
              'with the administrator operating this demo instance (dedicated email pending owner confirmation).'
            )}
          </p>
        </section>

        <section className="bg-stone-100 border border-stone-200 rounded-xl p-4 text-xs text-stone-600 flex items-start gap-2.5">
          <Server className="w-4 h-4 flex-shrink-0 mt-0.5 text-stone-500" />
          <p>
            <strong>Important:</strong> Do not upload sensitive personal data, emergency incidents, or photos
            containing identifiable bystanders to a demonstration deployment. AI severity estimates are
            provisional 2D estimates and are not certified engineering measurements.
          </p>
        </section>

        <div className="pt-2 flex flex-wrap gap-4 text-xs font-medium text-[#14462a]">
          <Link to="/report" className="hover:underline">Submit a report</Link>
          <Link to="/track" className="hover:underline">Track a report</Link>
          <a href="/THIRD_PARTY_NOTICES.txt" target="_blank" rel="noopener noreferrer" className="hover:underline">Third-Party Notices</a>
          <Link to="/" className="hover:underline">Back to homepage</Link>
        </div>
      </main>
    </div>
  );
}
