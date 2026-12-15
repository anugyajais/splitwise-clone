import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Copy, Link2, Pencil, Plus, Trash2 } from 'lucide-react';
import ui from '../../styles/ui.module.css';
import styles from './group.module.css';
import { apiCall } from '../../utils/api';
import { useApi } from '../../utils/useApi';
import { ErrorBox } from '../../components/Common';
import { formatDate, groupMembers, personName, todayIso } from '../../utils/format';
import { useGroup } from './GroupLayout';

export default function MembersTab() {
  const { group, reloadGroup, isAdmin } = useGroup();
  const [error, setError] = useState('');

  // Run an API change, then reload the group; show the error if it fails.
  const act = async (fn) => {
    setError('');
    try {
      await fn();
      reloadGroup();
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    }
  };

  const people = groupMembers(group);
  return (
    <>
      <ErrorBox error={error} />
      <section className={ui.card} aria-labelledby="members-title">
        <h2 id="members-title" className={ui.sectionTitle}>Members</h2>
        <p className={`${ui.hint}`} style={{ marginTop: 0 }}>
          People only share expenses dated while they were members. A guest can have more than one period.
        </p>
        {people.map((person) => (
          <MemberCard key={person.id} person={person} group={group} isAdmin={isAdmin} act={act} />
        ))}
      </section>
      {isAdmin && (
        <>
          <InviteSection group={group} />
          <AddPlaceholder group={group} act={act} />
          <GroupSettings group={group} act={act} />
        </>
      )}
    </>
  );
}

function MemberCard({ person, group, isAdmin, act }) {
  const periods = group.memberships.filter((m) => m.user.id === person.id);
  const [editing, setEditing] = useState(null); // membership id, or 'new'

  return (
    <div className={styles.memberCard}>
      <div className={ui.row}>
        <strong>{personName(person)}</strong>
        {person.is_placeholder && <span className={ui.badge}>no account yet</span>}
      </div>
      {periods.map((m) => (
        <div key={m.id}>
          <div className={styles.period}>
            <span>
              {formatDate(m.joined_on)} – {m.left_on ? formatDate(m.left_on) : 'now'}
            </span>
            {m.role === 'ADMIN' && <span className={ui.badgeOk}>admin</span>}
            {isAdmin && editing !== m.id && (
              <>
                <button type="button" className={ui.ghost} onClick={() => setEditing(m.id)}
                  aria-label={`Edit ${personName(person)}'s period from ${m.joined_on}`}>
                  <Pencil size={15} aria-hidden="true" />
                </button>
                {periods.length > 1 && (
                  <button type="button" className={ui.ghost}
                    aria-label={`Remove ${personName(person)}'s period from ${m.joined_on}`}
                    onClick={() => act(() => apiCall(`/groups/${group.id}/members/${m.id}/`, 'DELETE'))}>
                    <Trash2 size={15} aria-hidden="true" />
                  </button>
                )}
              </>
            )}
          </div>
          {editing === m.id && (
            <PeriodForm
              initial={m}
              onCancel={() => setEditing(null)}
              onSave={async (values) => {
                if (await act(() => apiCall(`/groups/${group.id}/members/${m.id}/`, 'PATCH', values))) setEditing(null);
              }}
            />
          )}
        </div>
      ))}
      {isAdmin && editing !== 'new' && (
        <button type="button" className={ui.ghost} onClick={() => setEditing('new')}>
          <Plus size={15} aria-hidden="true" /> Add another period
        </button>
      )}
      {editing === 'new' && (
        <PeriodForm
          initial={{ joined_on: todayIso(), left_on: null, role: 'MEMBER' }}
          onCancel={() => setEditing(null)}
          onSave={async (values) => {
            const ok = await act(() => apiCall(`/groups/${group.id}/members/`, 'POST', { ...values, user_id: person.id }));
            if (ok) setEditing(null);
          }}
        />
      )}
    </div>
  );
}

function PeriodForm({ initial, onSave, onCancel }) {
  const [values, setValues] = useState({
    joined_on: initial.joined_on, left_on: initial.left_on || '', role: initial.role,
  });
  const submit = (e) => {
    e.preventDefault();
    onSave({ ...values, left_on: values.left_on || null });
  };
  return (
    <form className={styles.inlineForm} onSubmit={submit}>
      <label className={ui.field}>
        <span className={ui.label}>Joined</span>
        <input type="date" className={ui.input} value={values.joined_on} required
          onChange={(e) => setValues({ ...values, joined_on: e.target.value })} />
      </label>
      <label className={ui.field}>
        <span className={ui.label}>Left</span>
        <input type="date" className={ui.input} value={values.left_on}
          onChange={(e) => setValues({ ...values, left_on: e.target.value })} />
      </label>
      <label className={ui.field}>
        <span className={ui.label}>Role</span>
        <select className={ui.input} value={values.role} onChange={(e) => setValues({ ...values, role: e.target.value })}>
          <option value="MEMBER">Member</option>
          <option value="ADMIN">Admin</option>
        </select>
      </label>
      <button type="submit" className={ui.primary}>Save</button>
      <button type="button" className={ui.button} onClick={onCancel}>Cancel</button>
    </form>
  );
}

function InviteSection({ group }) {
  const invites = useApi(`/groups/${group.id}/invites/`);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(null);
  const url = (token) => `${window.location.origin}/invite/${token}`;

  const create = async () => {
    setError('');
    try {
      await apiCall(`/groups/${group.id}/invites/`, 'POST');
      invites.reload();
    } catch (err) {
      setError(err.message);
    }
  };
  const copy = async (token) => {
    try {
      await navigator.clipboard.writeText(url(token));
      setCopied(token);
    } catch {
      setCopied(null);
    }
  };

  return (
    <section className={ui.card} aria-labelledby="invite-title">
      <div className={ui.spread}>
        <h2 id="invite-title" className={ui.sectionTitle} style={{ margin: 0 }}>Invite people</h2>
        <button type="button" className={ui.button} onClick={create}>
          <Link2 size={16} aria-hidden="true" /> New invite link
        </button>
      </div>
      <p className={ui.hint}>Each link works once and expires after 7 days. They join as members from today.</p>
      <ErrorBox error={error || invites.error} />
      {invites.data?.map((invite) => (
        <div key={invite.token} className={styles.copyBox}>
          <input className={ui.input} readOnly value={url(invite.token)} aria-label="Invite link"
            onFocus={(e) => e.target.select()} />
          <button type="button" className={ui.button} onClick={() => copy(invite.token)}>
            <Copy size={16} aria-hidden="true" /> {copied === invite.token ? 'Copied' : 'Copy'}
          </button>
        </div>
      ))}
    </section>
  );
}

function AddPlaceholder({ group, act }) {
  const [form, setForm] = useState({ display_name: '', joined_on: todayIso(), left_on: '' });
  const submit = async (e) => {
    e.preventDefault();
    const ok = await act(() => apiCall(`/groups/${group.id}/members/`, 'POST', { ...form, left_on: form.left_on || null }));
    if (ok) setForm({ display_name: '', joined_on: todayIso(), left_on: '' });
  };
  return (
    <section className={ui.card} aria-labelledby="placeholder-title">
      <h2 id="placeholder-title" className={ui.sectionTitle}>Add someone without an account</h2>
      <p className={ui.hint} style={{ marginTop: 0 }}>
        For a guest or a flatmate who hasn't signed up. They can be part of expenses but can't log in.
      </p>
      <form className={styles.inlineForm} onSubmit={submit}>
        <label className={ui.field}>
          <span className={ui.label}>Name</span>
          <input className={ui.input} value={form.display_name} required
            onChange={(e) => setForm({ ...form, display_name: e.target.value })} />
        </label>
        <label className={ui.field}>
          <span className={ui.label}>From</span>
          <input type="date" className={ui.input} value={form.joined_on} required
            onChange={(e) => setForm({ ...form, joined_on: e.target.value })} />
        </label>
        <label className={ui.field}>
          <span className={ui.label}>Until</span>
          <input type="date" className={ui.input} value={form.left_on}
            onChange={(e) => setForm({ ...form, left_on: e.target.value })} />
        </label>
        <button type="submit" className={ui.primary}>Add</button>
      </form>
    </section>
  );
}

function GroupSettings({ group, act }) {
  const [name, setName] = useState(group.name);
  const navigate = useNavigate();
  const remove = async () => {
    if (!window.confirm(`Delete ${group.name}? Every balance must be settled first. The history is kept.`)) return;
    const ok = await act(() => apiCall(`/groups/${group.id}/`, 'DELETE'));
    if (ok) navigate('/');
  };
  return (
    <section className={ui.card} aria-labelledby="settings-title">
      <h2 id="settings-title" className={ui.sectionTitle}>Group settings</h2>
      <form className={styles.inlineForm}
        onSubmit={(e) => { e.preventDefault(); act(() => apiCall(`/groups/${group.id}/`, 'PATCH', { name })); }}>
        <label className={ui.field}>
          <span className={ui.label}>Name</span>
          <input className={ui.input} value={name} required onChange={(e) => setName(e.target.value)} />
        </label>
        <button type="submit" className={ui.button}>Rename</button>
      </form>
      <label className={ui.row} style={{ margin: '1rem 0' }}>
        <input type="checkbox" checked={group.simplify_debts}
          onChange={(e) => act(() => apiCall(`/groups/${group.id}/`, 'PATCH', { simplify_debts: e.target.checked }))} />
        <span>Simplify debts (fewer payments to settle up)</span>
      </label>
      <button type="button" className={ui.danger} onClick={remove}>
        <Trash2 size={16} aria-hidden="true" /> Delete group
      </button>
    </section>
  );
}
