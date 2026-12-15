import { useState } from 'react';
import ui from '../styles/ui.module.css';
import { apiCall } from '../utils/api';
import { ErrorBox, Loading } from '../components/Common';
import { useMe } from '../components/Layout';

export default function Account() {
  const { me, reloadMe } = useMe();
  if (!me) return <Loading />;
  return <AccountForm key={me.id} me={me} onSaved={reloadMe} />;
}

function AccountForm({ me, onSaved }) {
  const [form, setForm] = useState({
    display_name: me.display_name || '',
    email: me.email || '',
    default_currency: me.default_currency || 'INR',
  });
  const [status, setStatus] = useState({ error: '', saved: false, busy: false });

  const submit = async (e) => {
    e.preventDefault();
    setStatus({ error: '', saved: false, busy: true });
    try {
      await apiCall('/auth/me/', 'PATCH', form);
      setStatus({ error: '', saved: true, busy: false });
      onSaved();
    } catch (err) {
      setStatus({ error: err.message, saved: false, busy: false });
    }
  };

  return (
    <div className={ui.page} style={{ maxWidth: 560 }}>
      <div className={ui.header}>
        <div>
          <h1 className={ui.title}>Your account</h1>
          <p className={ui.subtitle}>Signed in as {me.username}</p>
        </div>
      </div>
      <form className={ui.card} onSubmit={submit}>
        <ErrorBox error={status.error} />
        {status.saved && <div className={ui.success} role="status">Saved.</div>}
        <div className={ui.field}>
          <label className={ui.label} htmlFor="display">Name shown to others</label>
          <input id="display" className={ui.input} value={form.display_name} required maxLength={100}
            onChange={(e) => setForm({ ...form, display_name: e.target.value })} />
        </div>
        <div className={ui.field}>
          <label className={ui.label} htmlFor="email">Email</label>
          <input id="email" type="email" className={ui.input} value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })} />
          <span className={ui.hint}>You can log in with it. Other members never see it.</span>
        </div>
        <div className={ui.field}>
          <label className={ui.label} htmlFor="currency">Default currency for new groups</label>
          <input id="currency" className={ui.input} value={form.default_currency} maxLength={3}
            onChange={(e) => setForm({ ...form, default_currency: e.target.value.toUpperCase() })} />
        </div>
        <button type="submit" className={ui.primary} disabled={status.busy}>Save</button>
      </form>
      <p className={`${ui.muted} ${ui.small}`}>
        Forgot your password? Ask a group admin to contact the app's administrator; password reset by email
        comes later.
      </p>
    </div>
  );
}
