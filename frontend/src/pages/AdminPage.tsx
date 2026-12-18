import React, { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Shield, Users, Settings, Clock, FileClock, UserPlus } from 'lucide-react';
import api from '../lib/api';
import { apiErrorMessage } from '../lib/errors';
import { useAuth } from '../features/auth/AuthContext';
import type { User, Team, SystemConfig, RetentionPreview, AuditEvent } from '../types';
import { Card, CardHeader, CardTitle } from '../components/Card';
import { Button } from '../components/Button';
import { Input, Select } from '../components/FormElements';
import { Alert } from '../components/Feedback';
import { formatDateTime } from '../lib/constants';

export default function AdminPage() {
  const { user: currentUser } = useAuth();
  const qc = useQueryClient();

  const [showCreate, setShowCreate] = useState(false);
  const [newEmail, setNewEmail] = useState('');
  const [newName, setNewName] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [newRole, setNewRole] = useState('coordinator');
  const [newTeamId, setNewTeamId] = useState('');
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const { data: users, isLoading: usersLoading } = useQuery<User[]>({
    queryKey: ['admin-users'],
    queryFn: () => api.get('/admin/users').then((r) => r.data),
  });

  const { data: teams } = useQuery<Team[]>({
    queryKey: ['teams', 'all'],
    queryFn: () => api.get('/teams?include_inactive=true').then((r) => r.data),
  });

  const { data: config } = useQuery<SystemConfig>({
    queryKey: ['admin-config'],
    queryFn: () => api.get('/admin/config').then((r) => r.data),
  });

  const { data: retention } = useQuery<RetentionPreview>({
    queryKey: ['admin-retention'],
    queryFn: () => api.get('/admin/retention/preview').then((r) => r.data),
  });

  const { data: auditEvents } = useQuery<Array<AuditEvent & { resource_type?: string; resource_id?: string | null }>>({
    queryKey: ['admin-audit'],
    queryFn: () => api.get('/admin/audit?limit=30').then((r) => r.data),
  });

  const createUser = useMutation({
    mutationFn: () =>
      api.post('/admin/users', {
        email: newEmail.trim(),
        full_name: newName.trim(),
        password: newPassword,
        role: newRole,
        team_id: newRole === 'repair_team' ? newTeamId || null : null,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin-users'] });
      qc.invalidateQueries({ queryKey: ['admin-audit'] });
      setMsg('Account created successfully.');
      setErr(null);
      setShowCreate(false);
      setNewEmail('');
      setNewName('');
      setNewPassword('');
      setNewRole('coordinator');
      setNewTeamId('');
    },
    onError: (e: unknown) => {
      setErr(apiErrorMessage(e, 'Failed to create account'));
      setMsg(null);
    },
  });

  const updateUser = useMutation({
    mutationFn: ({ id, payload }: { id: string; payload: Record<string, unknown> }) =>
      api.patch(`/admin/users/${id}`, payload),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin-users'] });
      qc.invalidateQueries({ queryKey: ['admin-audit'] });
      setMsg('Account updated.');
      setErr(null);
    },
    onError: (e: unknown) => {
      setErr(apiErrorMessage(e, 'Failed to update account'));
      setMsg(null);
    },
  });

  return (
    <div className="p-6 max-w-6xl space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-gray-900 flex items-center gap-2">
            <Shield className="w-5 h-5 text-[#14462a]" />
            Administration &amp; Governance
          </h1>
          <p className="text-xs text-gray-500 mt-1">
            Manage user roles, review non-secret runtime configuration, retention policy preview, and audit logs.
          </p>
        </div>
        <Button icon={<UserPlus className="w-4 h-4" />} onClick={() => setShowCreate((v) => !v)}>
          {showCreate ? 'Close form' : 'Create account'}
        </Button>
      </div>

      {msg && <Alert type="success" message={msg} />}
      {err && <Alert type="error" message={err} />}

      {showCreate && (
        <Card>
          <CardHeader>
            <CardTitle>Create user account</CardTitle>
          </CardHeader>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <Input
              label="Full name *"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="e.g. Ward Coordinator"
            />
            <Input
              label="Email *"
              type="email"
              value={newEmail}
              onChange={(e) => setNewEmail(e.target.value)}
              placeholder="name@example.org"
            />
            <Input
              label="Initial password * (min 12 chars)"
              type="password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="At least 12 characters"
            />
            <Select
              label="Role"
              value={newRole}
              onChange={(e) => setNewRole(e.target.value)}
              options={[
                { value: 'citizen', label: 'Citizen' },
                { value: 'coordinator', label: 'Coordinator' },
                { value: 'repair_team', label: 'Repair Team' },
                { value: 'admin', label: 'Admin' },
              ]}
            />
            {newRole === 'repair_team' && (
              <Select
                label="Assigned repair team *"
                value={newTeamId}
                onChange={(e) => setNewTeamId(e.target.value)}
                options={[
                  { value: '', label: 'Select a team…' },
                  ...(teams ?? []).map((t) => ({ value: t.id, label: t.name })),
                ]}
              />
            )}
          </div>
          <div className="flex justify-end gap-2 mt-4">
            <Button variant="secondary" onClick={() => setShowCreate(false)}>Cancel</Button>
            <Button
              loading={createUser.isPending}
              disabled={!newName.trim() || !newEmail.trim() || newPassword.length < 12 || (newRole === 'repair_team' && !newTeamId)}
              onClick={() => createUser.mutate()}
            >
              Create account
            </Button>
          </div>
        </Card>
      )}

      {/* Users table */}
      <Card padding={false} className="overflow-hidden">
        <div className="p-4 border-b border-gray-100 flex items-center gap-2">
          <Users className="w-4 h-4 text-[#14462a]" />
          <h2 className="text-sm font-semibold text-gray-900">Accounts ({users?.length ?? 0})</h2>
        </div>
        {usersLoading ? (
          <div className="p-4 text-xs text-gray-500">Loading accounts…</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-gray-50 text-gray-500 uppercase tracking-wider text-[10px]">
                <tr>
                  <th className="text-left px-4 py-2.5">Name</th>
                  <th className="text-left px-4 py-2.5">Email</th>
                  <th className="text-left px-4 py-2.5">Role</th>
                  <th className="text-left px-4 py-2.5">Status</th>
                  <th className="text-left px-4 py-2.5">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {(users ?? []).map((u) => {
                  const isSelf = u.id === currentUser?.id;
                  return (
                    <tr key={u.id} className="hover:bg-gray-50">
                      <td className="px-4 py-2.5 font-medium text-gray-900">
                        {u.full_name} {isSelf && <span className="text-[10px] text-gray-400">(you)</span>}
                      </td>
                      <td className="px-4 py-2.5 text-gray-600">{u.email}</td>
                      <td className="px-4 py-2.5">
                        {!isSelf ? (
                          <select
                            aria-label={`Role for ${u.email}`}
                            value={u.role}
                            onChange={(e) => updateUser.mutate({ id: u.id, payload: { role: e.target.value } })}
                            className="border border-gray-200 rounded px-1.5 py-1 text-xs bg-white"
                          >
                            <option value="citizen">Citizen</option>
                            <option value="coordinator">Coordinator</option>
                            <option value="repair_team">Repair Team</option>
                            <option value="admin">Admin</option>
                          </select>
                        ) : (
                          <span className="capitalize">{u.role.replace('_', ' ')}</span>
                        )}
                      </td>
                      <td className="px-4 py-2.5">
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-medium border ${
                          u.is_active ? 'bg-green-50 text-green-700 border-green-200' : 'bg-gray-100 text-gray-500 border-gray-200'
                        }`}>
                          {u.is_active ? 'Active' : 'Inactive'}
                        </span>
                      </td>
                      <td className="px-4 py-2.5">
                        {!isSelf && (
                          <div className="flex flex-wrap items-center gap-2">
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => updateUser.mutate({ id: u.id, payload: { is_active: !u.is_active } })}
                            >
                              {u.is_active ? 'Deactivate' : 'Activate'}
                            </Button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Config + Retention */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Settings className="w-4 h-4 text-[#14462a]" />
              System Configuration (non-secret)
            </CardTitle>
          </CardHeader>
          {config ? (
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
              <dt className="text-gray-500">Environment</dt><dd className="font-mono font-medium">{config.environment}</dd>
              <dt className="text-gray-500">Database</dt><dd className="font-mono">{config.database_driver}</dd>
              <dt className="text-gray-500">Storage backend</dt><dd className="font-mono">{config.storage_backend}</dd>
              <dt className="text-gray-500">Public /uploads</dt><dd className={config.public_uploads_enabled ? 'text-amber-700 font-semibold' : 'text-emerald-700 font-semibold'}>{config.public_uploads_enabled ? 'Enabled' : 'Disabled (signed URLs)'}</dd>
              <dt className="text-gray-500">Public API docs</dt><dd>{config.api_docs_enabled ? 'Enabled' : 'Disabled'}</dd>
              <dt className="text-gray-500">YOLO model</dt><dd>{config.model_enabled ? (config.model_available ? 'Loaded' : 'Enabled (unavailable)') : 'Disabled'}</dd>
              <dt className="text-gray-500">Hotspots</dt><dd>{config.hotspot_analysis_enabled ? 'Enabled' : 'Disabled'}</dd>
              <dt className="text-gray-500">AI Copilot</dt><dd>{config.ai_copilot_enabled ? `Enabled (${config.llm_provider}${config.llm_model ? `: ${config.llm_model}` : ''})` : 'Disabled'}</dd>
              <dt className="text-gray-500">Trusted proxy hops</dt><dd>{config.behind_trusted_proxy ? String(config.trusted_proxy_hops) : 'Off'}</dd>
              <dt className="text-gray-500">Upload limits</dt><dd>{config.max_upload_size_mb} MB img / {config.max_video_upload_size_mb} MB vid</dd>
            </dl>
          ) : (
            <p className="text-xs text-gray-500">Loading configuration…</p>
          )}
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Clock className="w-4 h-4 text-[#14462a]" />
              Retention Policy Preview
            </CardTitle>
          </CardHeader>
          {retention ? (
            <div className="space-y-2 text-xs text-gray-700">
              <p><strong>Configured window:</strong> {retention.retention_days} days</p>
              <p>
                <strong>Owner approval:</strong>{' '}
                {retention.retention_policy_approved ? (
                  <span className="text-emerald-700 font-medium">Approved</span>
                ) : (
                  <span className="text-amber-700 font-medium">Pending approval (default only)</span>
                )}
              </p>
              <p><strong>Closed reports older than cutoff:</strong> {retention.eligible_closed_reports}</p>
              <p><strong>Auto-deletion:</strong> Disabled (manual admin deletion only)</p>
              <p className="text-gray-500 pt-1">{retention.note}</p>
            </div>
          ) : (
            <p className="text-xs text-gray-500">Loading retention preview…</p>
          )}
        </Card>
      </div>

      {/* Audit log */}
      <Card padding={false} className="overflow-hidden">
        <div className="p-4 border-b border-gray-100 flex items-center gap-2">
          <FileClock className="w-4 h-4 text-[#14462a]" />
          <h2 className="text-sm font-semibold text-gray-900">Recent Audit Events</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-gray-50 text-gray-500 uppercase tracking-wider text-[10px]">
              <tr>
                <th className="text-left px-4 py-2">When</th>
                <th className="text-left px-4 py-2">Action</th>
                <th className="text-left px-4 py-2">Actor</th>
                <th className="text-left px-4 py-2">Resource</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {(auditEvents ?? []).map((e) => (
                <tr key={e.id}>
                  <td className="px-4 py-2 text-gray-500 whitespace-nowrap">{formatDateTime(e.created_at)}</td>
                  <td className="px-4 py-2 font-mono">{e.action}</td>
                  <td className="px-4 py-2 text-gray-600">{e.actor_email ?? '—'}</td>
                  <td className="px-4 py-2 font-mono text-gray-500">{e.resource_type ?? '—'}:{e.resource_id?.slice(0, 8) ?? '—'}</td>
                </tr>
              ))}
              {!auditEvents?.length && (
                <tr><td colSpan={4} className="px-4 py-4 text-center text-gray-500">No audit events recorded yet.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
