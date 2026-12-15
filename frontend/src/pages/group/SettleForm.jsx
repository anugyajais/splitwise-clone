import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Trash2 } from 'lucide-react';
import ui from '../../styles/ui.module.css';
import styles from './forms.module.css';
import { apiCall } from '../../utils/api';
import { useApi } from '../../utils/useApi';
import { ErrorBox, Loading } from '../../components/Common';
import { formatMoney, groupMembers, personName, todayIso } from '../../utils/format';
import { useMe } from '../../components/Layout';
import { useGroup } from './GroupLayout';

export default function SettleForm() {
  const { settlementId } = useParams();
  const { data: settlement, error } = useApi(settlementId ? `/settlements/${settlementId}/` : null);
  if (settlementId && error) return <ErrorBox error={error} />;
  if (settlementId && !settlement) return <Loading />;
  return <SettleEditor key={settlementId || 'new'} settlement={settlement} />;
}

function SettleEditor({ settlement }) {
  const { group } = useGroup();
  const { me } = useMe();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const members = groupMembers(group);
  const [form, setForm] = useState(() => (settlement ? {
    from_user: settlement.from_user.id,
    to_user: settlement.to_user.id,
    amount: settlement.amount,
    currency: settlement.currency,
    fx_rate: settlement.currency === group.base_currency ? '' : String(Number(settlement.fx_rate)),
    rateTouched: true,
    date: settlement.date,
    note: settlement.note,
  } : {
    from_user: Number(params.get('from')) || me?.id || '',
    to_user: Number(params.get('to')) || '',
    amount: params.get('amount') || '',
    currency: group.base_currency,
    fx_rate: '',
    rateTouched: false,
    date: todayIso(),
    note: '',
  }));
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (changes) => setForm((f) => ({ ...f, ...changes }));
  const foreign = form.currency.length === 3 && form.currency !== group.base_currency;
  const readOnly = !group.is_current_member || Boolean(settlement?.deleted_at);

  useEffect(() => {
    if (!foreign || form.rateTouched) return undefined;
    let cancelled = false;
    apiCall(`/groups/${group.id}/fx-rate/?currency=${form.currency}&date=${form.date}`).then(
      (data) => !cancelled && setForm((f) => (f.rateTouched ? f : { ...f, fx_rate: data.rate ? String(Number(data.rate)) : '' })),
      () => {},
    );
    return () => {
      cancelled = true;
    };
  }, [foreign, form.currency, form.date, form.rateTouched, group.id]);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    const payload = {
      group: group.id,
      from_user: Number(form.from_user),
      to_user: Number(form.to_user),
      amount: form.amount,
      currency: form.currency,
      fx_rate: foreign ? form.fx_rate : null,
      date: form.date,
      note: form.note,
    };
    try {
      await apiCall(settlement ? `/settlements/${settlement.id}/` : '/settlements/', settlement ? 'PUT' : 'POST', payload);
      navigate(`/groups/${group.id}`);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!window.confirm('Delete this payment? You can restore it later from the Expenses tab.')) return;
    try {
      await apiCall(`/settlements/${settlement.id}/`, 'DELETE');
      navigate(`/groups/${group.id}/expenses`);
    } catch (err) {
      setError(err.message);
    }
  };

  const people = (exclude) => members.filter((u) => u.id !== Number(exclude));

  return (
    <form className={ui.card} onSubmit={submit} style={{ maxWidth: 560 }}>
      <h2 className={ui.sectionTitle}>{settlement ? 'Edit payment' : 'Record a payment'}</h2>
      <p className={ui.hint} style={{ marginTop: 0 }}>
        This records money that changed hands outside the app, e.g. cash or UPI.
      </p>
      {settlement?.deleted_at && <div className={ui.notice}>This payment was deleted.</div>}
      <ErrorBox error={error} />
      <fieldset disabled={readOnly} className={styles.fieldset}>
        <div className={ui.grid2}>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="from">Who paid</label>
            <select id="from" className={ui.input} value={form.from_user} required
              onChange={(e) => set({ from_user: e.target.value })}>
              <option value="">Choose…</option>
              {people(form.to_user).map((u) => <option key={u.id} value={u.id}>{personName(u)}</option>)}
            </select>
          </div>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="to">Paid to</label>
            <select id="to" className={ui.input} value={form.to_user} required
              onChange={(e) => set({ to_user: e.target.value })}>
              <option value="">Choose…</option>
              {people(form.from_user).map((u) => <option key={u.id} value={u.id}>{personName(u)}</option>)}
            </select>
          </div>
        </div>
        <div className={styles.threeCols}>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="amount">Amount</label>
            <input id="amount" className={ui.input} value={form.amount} inputMode="decimal" required
              onChange={(e) => set({ amount: e.target.value })} />
          </div>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="currency">Currency</label>
            <input id="currency" className={ui.input} value={form.currency} maxLength={3} required
              onChange={(e) => set({ currency: e.target.value.toUpperCase(), rateTouched: false })} />
          </div>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="date">Date</label>
            <input id="date" type="date" className={ui.input} value={form.date} required
              onChange={(e) => set({ date: e.target.value })} />
          </div>
        </div>
        {foreign && (
          <div className={ui.field}>
            <label className={ui.label} htmlFor="fx">1 {form.currency} = ? {group.base_currency}</label>
            <input id="fx" className={ui.input} value={form.fx_rate} inputMode="decimal" required
              onChange={(e) => set({ fx_rate: e.target.value, rateTouched: true })} />
            {form.fx_rate && form.amount && (
              <span className={ui.hint}>≈ {formatMoney(Number(form.amount) * Number(form.fx_rate), group.base_currency)}</span>
            )}
          </div>
        )}
        <div className={ui.field}>
          <label className={ui.label} htmlFor="note">Note</label>
          <input id="note" className={ui.input} value={form.note} onChange={(e) => set({ note: e.target.value })} />
        </div>
      </fieldset>
      <div className={ui.spread}>
        <div className={ui.row}>
          {!readOnly && <button type="submit" className={ui.primary} disabled={busy}>Save payment</button>}
          <Link to={`/groups/${group.id}`} className={ui.button}>Cancel</Link>
        </div>
        {settlement && !readOnly && (
          <button type="button" className={ui.danger} onClick={remove}>
            <Trash2 size={16} aria-hidden="true" /> Delete
          </button>
        )}
      </div>
    </form>
  );
}
