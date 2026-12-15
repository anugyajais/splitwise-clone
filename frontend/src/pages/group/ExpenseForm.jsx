import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Trash2 } from 'lucide-react';
import ui from '../../styles/ui.module.css';
import styles from './forms.module.css';
import { apiCall } from '../../utils/api';
import { useApi } from '../../utils/useApi';
import { ErrorBox, Loading } from '../../components/Common';
import { SPLIT_LABELS, formatMoney, groupMembers, isMemberOn, personName, todayIso } from '../../utils/format';
import { paiseToText, previewSplit } from '../../utils/money';
import { useMe } from '../../components/Layout';
import { useGroup } from './GroupLayout';

export default function ExpenseForm() {
  const { expenseId } = useParams();
  const { data: expense, error } = useApi(expenseId ? `/expenses/${expenseId}/` : null);
  if (expenseId && error) return <ErrorBox error={error} />;
  if (expenseId && !expense) return <Loading />;
  return <ExpenseEditor key={expenseId || 'new'} expense={expense} />;
}

function initialState(expense, group, me) {
  if (expense) {
    const participants = {};
    for (const share of expense.shares) {
      const isParticipant = Number(share.owed_amount) !== 0 || share.split_input !== null;
      if (isParticipant) {
        participants[share.user.id] = share.split_input !== null ? String(Number(share.split_input)) : '';
      }
    }
    return {
      description: expense.description,
      amount: expense.amount,
      currency: expense.currency,
      fxRate: expense.currency === group.base_currency ? '' : String(Number(expense.fx_rate)),
      rateTouched: true,
      date: expense.date,
      paidBy: expense.paid_by?.id ?? '',
      splitType: expense.split_type,
      participants,
      notes: expense.notes,
    };
  }
  const date = todayIso();
  const present = groupMembers(group).filter((u) => isMemberOn(group, u.id, date));
  return {
    description: '',
    amount: '',
    currency: group.base_currency,
    fxRate: '',
    rateTouched: false,
    date,
    paidBy: present.some((u) => u.id === me?.id) ? me.id : present[0]?.id ?? '',
    splitType: 'EQUAL',
    participants: Object.fromEntries(present.map((u) => [u.id, ''])),
    notes: '',
  };
}

function ExpenseEditor({ expense }) {
  const { group } = useGroup();
  const { me } = useMe();
  const navigate = useNavigate();
  const [form, setForm] = useState(() => initialState(expense, group, me));
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (changes) => setForm((f) => ({ ...f, ...changes }));

  const foreign = form.currency.length === 3 && form.currency !== group.base_currency;
  const readOnly = !group.is_current_member || Boolean(expense?.deleted_at);
  const members = groupMembers(group);
  const present = members.filter((u) => isMemberOn(group, u.id, form.date));
  const absent = members.filter((u) => !isMemberOn(group, u.id, form.date));

  // Pre-fill the exchange rate from the group's rate table, unless the user typed one.
  useEffect(() => {
    if (!foreign || form.rateTouched || !form.date) return undefined;
    let cancelled = false;
    apiCall(`/groups/${group.id}/fx-rate/?currency=${form.currency}&date=${form.date}`).then(
      (data) => !cancelled && setForm((f) => (f.rateTouched ? f : { ...f, fxRate: data.rate ? String(Number(data.rate)) : '' })),
      () => {},
    );
    return () => {
      cancelled = true;
    };
  }, [foreign, form.currency, form.date, form.rateTouched, group.id]);

  const entries = Object.entries(form.participants).map(([id, value]) => ({ userId: Number(id), value }));
  const preview = previewSplit(form.splitType, form.amount, entries, Number(form.paidBy));
  const outsiders = entries.filter((e) => !isMemberOn(group, e.userId, form.date));
  const payerAbsent = form.paidBy && !isMemberOn(group, Number(form.paidBy), form.date);
  const problem = preview.problem
    || (outsiders.length ? `${outsiders.map((e) => personName(members.find((u) => u.id === e.userId))).join(', ')} wasn't a member on this date.` : null)
    || (payerAbsent ? "The payer wasn't a member on this date." : null)
    || (!form.paidBy ? 'Choose who paid.' : null)
    || (foreign && !form.fxRate ? `Enter the ${form.currency} to ${group.base_currency} rate.` : null);

  const toggle = (userId) => {
    const next = { ...form.participants };
    if (userId in next) delete next[userId];
    else next[userId] = '';
    set({ participants: next });
  };

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    const payload = {
      group: group.id,
      description: form.description,
      notes: form.notes,
      date: form.date,
      amount: form.amount,
      currency: form.currency,
      fx_rate: foreign ? form.fxRate : null,
      split_type: form.splitType,
      paid_by: Number(form.paidBy),
      splits: entries.map((entry) => ({
        user_id: entry.userId,
        value: form.splitType === 'EQUAL' ? null : entry.value,
      })),
    };
    try {
      await apiCall(expense ? `/expenses/${expense.id}/` : '/expenses/', expense ? 'PUT' : 'POST', payload);
      navigate(`/groups/${group.id}/expenses`);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!window.confirm('Delete this expense? You can restore it later from the Expenses tab.')) return;
    try {
      await apiCall(`/expenses/${expense.id}/`, 'DELETE');
      navigate(`/groups/${group.id}/expenses`);
    } catch (err) {
      setError(err.message);
    }
  };

  const restore = async () => {
    try {
      await apiCall(`/expenses/${expense.id}/restore/`, 'POST');
      navigate(`/groups/${group.id}/expenses`);
    } catch (err) {
      setError(err.message);
    }
  };

  const valueLabel = { EXACT: 'Amount', PERCENTAGE: '%', SHARES: 'Shares' }[form.splitType];

  return (
    <form className={ui.card} onSubmit={submit}>
      <div className={ui.spread}>
        <h2 className={ui.sectionTitle} style={{ margin: 0 }}>{expense ? 'Edit expense' : 'Add an expense'}</h2>
        {expense?.source === 'IMPORT' && <span className={ui.badge}>imported</span>}
      </div>
      {expense?.deleted_at && (
        <div className={ui.notice}>
          This expense was deleted.{' '}
          {group.is_current_member && <button type="button" className={ui.button} onClick={restore}>Restore it</button>}
        </div>
      )}
      <ErrorBox error={error} />

      <fieldset disabled={readOnly} className={styles.fieldset}>
        <div className={ui.field}>
          <label className={ui.label} htmlFor="description">Description</label>
          <input id="description" className={ui.input} value={form.description} required maxLength={255}
            onChange={(e) => set({ description: e.target.value })} placeholder="e.g. Groceries" />
        </div>

        <div className={styles.threeCols}>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="amount">Amount</label>
            <input id="amount" className={ui.input} value={form.amount} required inputMode="decimal"
              onChange={(e) => set({ amount: e.target.value })} placeholder="0.00" />
          </div>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="currency">Currency</label>
            <input id="currency" className={ui.input} value={form.currency} maxLength={3} required
              onChange={(e) => set({ currency: e.target.value.toUpperCase(), rateTouched: false })} />
          </div>
          <div className={ui.field}>
            <label className={ui.label} htmlFor="date">Date</label>
            <input id="date" type="date" className={ui.input} value={form.date} required
              onChange={(e) => set({ date: e.target.value, rateTouched: expense ? form.rateTouched : false })} />
          </div>
        </div>

        {foreign && (
          <div className={ui.field}>
            <label className={ui.label} htmlFor="fx">1 {form.currency} = ? {group.base_currency}</label>
            <input id="fx" className={ui.input} value={form.fxRate} inputMode="decimal"
              onChange={(e) => set({ fxRate: e.target.value, rateTouched: true })} />
            <span className={ui.hint}>
              Saved with the expense, so this balance never changes when rates move.
              {form.fxRate && form.amount && Number(form.amount) > 0 &&
                ` ≈ ${formatMoney(Number(form.amount) * Number(form.fxRate), group.base_currency)}`}
            </span>
          </div>
        )}

        <div className={ui.field}>
          <label className={ui.label} htmlFor="paid-by">Paid by</label>
          <select id="paid-by" className={ui.input} value={form.paidBy} onChange={(e) => set({ paidBy: e.target.value })}>
            <option value="">Choose…</option>
            {present.map((u) => <option key={u.id} value={u.id}>{personName(u)}</option>)}
          </select>
        </div>

        <div className={ui.field}>
          <span className={ui.label} id="split-label">Split</span>
          <div className={styles.segmented} role="radiogroup" aria-labelledby="split-label">
            {Object.entries(SPLIT_LABELS).map(([value, label]) => (
              <button key={value} type="button" role="radio" aria-checked={form.splitType === value}
                className={form.splitType === value ? styles.segmentActive : styles.segment}
                onClick={() => set({ splitType: value })}>
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className={styles.participants}>
          <div className={ui.spread}>
            <span className={ui.label}>Between</span>
            <span className={ui.row}>
              <button type="button" className={ui.ghost}
                onClick={() => set({ participants: Object.fromEntries(present.map((u) => [u.id, form.participants[u.id] ?? ''])) })}>
                Everyone
              </button>
              <button type="button" className={ui.ghost} onClick={() => set({ participants: {} })}>None</button>
            </span>
          </div>
          {present.map((u) => {
            const checked = u.id in form.participants;
            const share = preview.shares?.[u.id];
            return (
              <div key={u.id} className={styles.participant}>
                <label className={ui.row}>
                  <input type="checkbox" checked={checked} onChange={() => toggle(u.id)} />
                  <span>{personName(u)}</span>
                </label>
                <span className={ui.row}>
                  {checked && valueLabel && (
                    <input className={`${ui.input} ${styles.valueInput}`} value={form.participants[u.id]}
                      inputMode="decimal" aria-label={`${valueLabel} for ${personName(u)}`} placeholder={valueLabel}
                      onChange={(e) => set({ participants: { ...form.participants, [u.id]: e.target.value } })} />
                  )}
                  <span className={`${ui.num} ${styles.share}`}>
                    {checked && share !== undefined ? formatMoney(paiseToText(share), form.currency) : ''}
                  </span>
                </span>
              </div>
            );
          })}
          {absent.length > 0 && (
            <p className={ui.hint}>
              Not members on this date: {absent.map(personName).join(', ')}.
            </p>
          )}
        </div>

        {problem ? (
          <div className={ui.notice} role="status">{problem}</div>
        ) : (
          <div className={ui.success} role="status">The split adds up to {formatMoney(form.amount, form.currency)}.</div>
        )}

        <div className={ui.field}>
          <label className={ui.label} htmlFor="notes">Notes</label>
          <textarea id="notes" className={ui.input} rows={2} value={form.notes}
            onChange={(e) => set({ notes: e.target.value })} />
        </div>
      </fieldset>

      <div className={ui.spread}>
        <div className={ui.row}>
          {!readOnly && <button type="submit" className={ui.primary} disabled={busy || Boolean(problem)}>Save</button>}
          <Link to={`/groups/${group.id}/expenses`} className={ui.button}>Cancel</Link>
        </div>
        {expense && !readOnly && (
          <button type="button" className={ui.danger} onClick={remove}>
            <Trash2 size={16} aria-hidden="true" /> Delete
          </button>
        )}
      </div>
    </form>
  );
}
