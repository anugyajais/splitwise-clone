import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Plus } from 'lucide-react';
import ui from '../styles/ui.module.css';
import { apiCall } from '../utils/api';
import { useApi } from '../utils/useApi';
import { ErrorBox, Loading } from '../components/Common';
import { groupMembers, personName } from '../utils/format';
import { useMe } from '../components/Layout';

export default function Groups() {
  const { data: groups, error, loading } = useApi('/groups/');
  const [creating, setCreating] = useState(false);

  return (
    <div className={ui.page}>
      <div className={ui.header}>
        <div>
          <h1 className={ui.title}>Your groups</h1>
          <p className={ui.subtitle}>Flats, trips, anything you share costs in.</p>
        </div>
        {!creating && (
          <button type="button" className={ui.primary} onClick={() => setCreating(true)}>
            <Plus size={18} aria-hidden="true" /> New group
          </button>
        )}
      </div>

      {creating && <CreateGroup onCancel={() => setCreating(false)} />}
      <ErrorBox error={error} />
      {loading && !groups && <Loading />}
      {groups && groups.length === 0 && !creating && (
        <div className={`${ui.card} ${ui.empty}`}>
          <p>You're not in any groups yet.</p>
          <p className={ui.small}>Create one, or open an invite link someone sent you.</p>
        </div>
      )}
      {groups?.map((group) => {
        const members = groupMembers(group);
        return (
          <Link key={group.id} to={`/groups/${group.id}`} className={`${ui.card} ${ui.link}`} style={{ display: 'block' }}>
            <div className={ui.spread}>
              <strong style={{ fontSize: '1.1rem' }}>{group.name}</strong>
              <span className={ui.badge}>{group.base_currency}</span>
            </div>
            <p className={`${ui.muted} ${ui.small}`} style={{ margin: '0.4rem 0 0' }}>
              {members.map(personName).join(', ')}
              {!group.is_current_member && ' · you have left this group'}
            </p>
          </Link>
        );
      })}
    </div>
  );
}

function CreateGroup({ onCancel }) {
  const { me } = useMe();
  const [form, setForm] = useState({ name: '', base_currency: me?.default_currency || 'INR', simplify_debts: true });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const group = await apiCall('/groups/', 'POST', form);
      navigate(`/groups/${group.id}/members`);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <form className={ui.card} onSubmit={submit}>
      <h2 className={ui.sectionTitle}>New group</h2>
      <ErrorBox error={error} />
      <div className={ui.grid2}>
        <div className={ui.field}>
          <label className={ui.label} htmlFor="group-name">Name</label>
          <input id="group-name" className={ui.input} value={form.name} required
            onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="e.g. Flat 4B" />
        </div>
        <div className={ui.field}>
          <label className={ui.label} htmlFor="group-currency">Currency</label>
          <input id="group-currency" className={ui.input} value={form.base_currency} maxLength={3} required
            onChange={(e) => setForm({ ...form, base_currency: e.target.value.toUpperCase() })} />
          <span className={ui.hint}>Balances are shown in this currency. It can't change once there are expenses.</span>
        </div>
      </div>
      <label className={ui.row} style={{ marginBottom: '1rem' }}>
        <input type="checkbox" checked={form.simplify_debts}
          onChange={(e) => setForm({ ...form, simplify_debts: e.target.checked })} />
        <span>Simplify debts (fewer payments to settle up)</span>
      </label>
      <div className={ui.row}>
        <button type="submit" className={ui.primary} disabled={busy}>Create group</button>
        <button type="button" className={ui.button} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
