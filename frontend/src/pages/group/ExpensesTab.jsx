import { useState } from 'react';
import { Link } from 'react-router-dom';
import ui from '../../styles/ui.module.css';
import styles from './group.module.css';
import { apiCall } from '../../utils/api';
import { useApi } from '../../utils/useApi';
import { ErrorBox, Loading } from '../../components/Common';
import { formatDate, formatMoney, personName } from '../../utils/format';
import { useMe } from '../../components/Layout';
import { useGroup } from './GroupLayout';

export default function ExpensesTab() {
  const { group } = useGroup();
  const { me } = useMe();
  const [showDeleted, setShowDeleted] = useState(false);
  const suffix = `?group=${group.id}${showDeleted ? '&include_deleted=1' : ''}`;
  const expenses = useApi(`/expenses/${suffix}`);
  const settlements = useApi(`/settlements/${suffix}`);
  const [actionError, setActionError] = useState('');

  const error = expenses.error || settlements.error;
  if (error) return <ErrorBox error={error} />;
  if (!expenses.data || !settlements.data) return <Loading />;

  const entries = [
    ...expenses.data.map((e) => ({ kind: 'expense', item: e, date: e.date, id: e.id })),
    ...settlements.data.map((s) => ({ kind: 'settlement', item: s, date: s.date, id: s.id })),
  ]
    .sort((a, b) => (a.date === b.date ? b.id - a.id : b.date.localeCompare(a.date)))
    .map((entry, index, all) => ({
      ...entry,
      heading: index === 0 || all[index - 1].date.slice(0, 7) !== entry.date.slice(0, 7),
    }));

  const restore = async (kind, id) => {
    setActionError('');
    try {
      await apiCall(`/${kind === 'expense' ? 'expenses' : 'settlements'}/${id}/restore/`, 'POST');
      expenses.reload();
      settlements.reload();
    } catch (err) {
      setActionError(err.message);
    }
  };

  return (
    <div className={ui.card}>
      <div className={ui.spread}>
        <h2 className={ui.sectionTitle} style={{ margin: 0 }}>Expenses and payments</h2>
        <label className={`${ui.row} ${ui.small}`}>
          <input type="checkbox" checked={showDeleted} onChange={(e) => setShowDeleted(e.target.checked)} />
          Show deleted
        </label>
      </div>
      <ErrorBox error={actionError} />
      {entries.length === 0 && (
        <p className={ui.empty}>
          Nothing here yet. Add an expense, or import your old spreadsheet from the Import tab.
        </p>
      )}
      {entries.map(({ kind, item, heading }) => {
        const month = item.date.slice(0, 7);
        return (
          <div key={`${kind}-${item.id}`}>
            {heading && (
              <h3 className={styles.dateHeading}>
                {new Date(`${month}-01T00:00:00`).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })}
              </h3>
            )}
            {kind === 'expense'
              ? <ExpenseEntry expense={item} group={group} me={me} onRestore={() => restore(kind, item.id)} />
              : <SettlementEntry settlement={item} group={group} onRestore={() => restore(kind, item.id)} />}
          </div>
        );
      })}
    </div>
  );
}

function ExpenseEntry({ expense, group, me, onRestore }) {
  const myShare = expense.shares.find((s) => s.user.id === me?.id);
  const effect = myShare ? Number(myShare.paid_amount) - Number(myShare.owed_amount) : 0;
  const deleted = Boolean(expense.deleted_at);
  return (
    <div className={styles.entry}>
      <Link to={`/groups/${group.id}/expenses/${expense.id}/edit`} className={`${ui.link} ${styles.entryMain}`}>
        <div className={`${styles.entryTitle} ${deleted ? styles.deleted : ''}`}>{expense.description}</div>
        <div className={`${ui.hint}`}>
          {formatDate(expense.date)} · {expense.paid_by ? `${personName(expense.paid_by)} paid` : 'several people paid'}{' '}
          {formatMoney(expense.amount, expense.currency)}
          {expense.source === 'IMPORT' && ' · imported'}
        </div>
      </Link>
      <div className={styles.entryAmount}>
        {deleted ? (
          group.is_current_member && <button type="button" className={ui.button} onClick={onRestore}>Restore</button>
        ) : myShare && effect !== 0 ? (
          <>
            <div className={effect > 0 ? ui.positive : ui.negative}>
              {formatMoney(Math.abs(effect), expense.currency)}
            </div>
            <div className={ui.hint}>{effect > 0 ? 'you lent' : 'you borrowed'}</div>
          </>
        ) : (
          <div className={ui.hint}>{myShare ? 'even' : 'not involved'}</div>
        )}
      </div>
    </div>
  );
}

function SettlementEntry({ settlement, group, onRestore }) {
  const deleted = Boolean(settlement.deleted_at);
  return (
    <div className={styles.entry}>
      <Link to={`/groups/${group.id}/settlements/${settlement.id}/edit`} className={`${ui.link} ${styles.entryMain}`}>
        <div className={`${styles.entryTitle} ${deleted ? styles.deleted : ''}`}>
          {personName(settlement.from_user)} paid {personName(settlement.to_user)}
        </div>
        <div className={ui.hint}>
          {formatDate(settlement.date)} · payment{settlement.note && ` · ${settlement.note}`}
        </div>
      </Link>
      <div className={styles.entryAmount}>
        {deleted
          ? group.is_current_member && <button type="button" className={ui.button} onClick={onRestore}>Restore</button>
          : <strong>{formatMoney(settlement.amount, settlement.currency)}</strong>}
      </div>
    </div>
  );
}
