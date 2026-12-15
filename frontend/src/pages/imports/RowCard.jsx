import { useState } from 'react';
import ui from '../../styles/ui.module.css';
import styles from './imports.module.css';
import { apiCall } from '../../utils/api';
import { SPLIT_LABELS, formatDateTime, groupMembers, isMemberOn, personName } from '../../utils/format';
import { CODE_LABELS, RAW_COLUMNS, STATUS_LABELS, describeValues, statusBadge } from './importText';

const UNDECIDED = ['CLEAN', 'NEEDS_REVIEW'];

export function RawCells({ raw, title }) {
  return (
    <div className={styles.raw}>
      {title && <div className={ui.label}>{title}</div>}
      <dl className={styles.rawList}>
        {RAW_COLUMNS.map((column) => (
          <div key={column} className={styles.rawItem}>
            <dt>{column}</dt>
            <dd>{raw[column] ? <code>{raw[column]}</code> : <span className={ui.muted}>empty</span>}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

export default function RowCard({ row, byLine, canAct, act, batchId, group, peopleById }) {
  const [editing, setEditing] = useState(false);
  const [compare, setCompare] = useState(null);
  const base = `/imports/${batchId}/rows/${row.id}/`;
  const undecided = UNDECIDED.includes(row.status);
  const proposal = row.parsed?.proposal;
  const options = [];
  for (const anomaly of row.anomalies) {
    for (const option of anomaly.options || []) {
      if (!options.some((o) => o.label === option.label)) options.push(option);
    }
  }
  const others = [...new Set(row.anomalies.map((a) => a.other_line).filter(Boolean))];
  const review = row.anomalies.filter((a) => a.handling === 'REVIEW');
  const automatic = row.anomalies.filter((a) => a.handling === 'AUTO');

  const approve = (body) => act(() => apiCall(`${base}approve/`, 'POST', body));
  const reject = () => {
    const reason = window.prompt('Why leave this row out? (optional)', '');
    if (reason !== null) act(() => apiCall(`${base}reject/`, 'POST', { reason }));
  };

  return (
    <article className={ui.card} aria-labelledby={`row-${row.id}`}>
      <div className={ui.spread}>
        <h3 id={`row-${row.id}`} className={styles.rowTitle}>
          Line {row.line_number}: {row.raw.description || <em>no description</em>}
        </h3>
        <span className={statusBadge(row.status, ui)}>{STATUS_LABELS[row.status]}</span>
      </div>

      <div className={styles.rowGrid}>
        <RawCells raw={row.raw} title="In the file" />
        <div>
          {review.length > 0 && (
            <ul className={styles.problems}>
              {review.map((a, index) => (
                <li key={`${a.code}-${index}`} className={a.resolved ? styles.resolved : ''}>
                  <span className={a.blocking && !a.resolved ? ui.badgeBad : ui.badgeWarn}>{CODE_LABELS[a.code] || a.code}</span>
                  {a.resolved && <span className={ui.badgeOk}>approved</span>}
                  <div>{a.message}</div>
                  {a.suggestion && !a.resolved && <div className={styles.suggestion}>Suggested: {a.suggestion}</div>}
                </li>
              ))}
            </ul>
          )}
          {automatic.length > 0 && (
            <ul className={styles.autoFixes}>
              {automatic.map((a, index) => (
                <li key={`${a.code}-${index}`}>
                  <span className={ui.badge}>fixed automatically</span> {a.message}
                </li>
              ))}
            </ul>
          )}
          {row.anomalies.length === 0 && <p className={ui.muted}>No problems found.</p>}

          <div className={styles.outcome}>
            <span className={ui.label}>{undecided ? 'Will be imported as' : 'Decision'}</span>
            <p>{describeValues(undecided ? proposal : row.resolution, peopleById)}</p>
            {!undecided && row.resolved_by && (
              <p className={ui.hint}>By {personName(row.resolved_by)}, {formatDateTime(row.resolved_at)}</p>
            )}
          </div>
        </div>
      </div>

      {others.length > 0 && (
        <div className={ui.row} style={{ marginTop: '0.75rem' }}>
          {others.map((line) => (
            <button key={line} type="button" className={ui.button} aria-expanded={compare === line}
              onClick={() => setCompare(compare === line ? null : line)}>
              {compare === line ? 'Hide' : 'Compare with'} line {line}
            </button>
          ))}
        </div>
      )}
      {compare && byLine[compare] && (
        <div className={styles.compare}>
          <RawCells raw={row.raw} title={`Line ${row.line_number}`} />
          <RawCells raw={byLine[compare].raw} title={`Line ${compare}`} />
        </div>
      )}

      {canAct && undecided && !editing && (
        <div className={styles.actions}>
          {proposal && row.status === 'NEEDS_REVIEW' && (
            <button type="button" className={ui.primary} onClick={() => approve({})}>Approve suggestion</button>
          )}
          {options.map((option) => (
            <button key={option.label} type="button" className={ui.button}
              onClick={() => approve({ values: option.values, choice: option.label })}>
              {option.label}
            </button>
          ))}
          <button type="button" className={ui.button} onClick={() => setEditing(true)}>Edit</button>
          <button type="button" className={ui.danger} onClick={reject}>Leave out</button>
        </div>
      )}
      {canAct && !undecided && row.status !== 'COMMITTED' && (
        <div className={styles.actions}>
          <button type="button" className={ui.button} onClick={() => act(() => apiCall(`${base}reopen/`, 'POST'))}>
            Change decision
          </button>
        </div>
      )}
      {editing && (
        <RowEditor
          draft={row.parsed?.draft || {}}
          group={group}
          onCancel={() => setEditing(false)}
          onSave={async (values) => {
            if (await approve({ values })) setEditing(false);
          }}
        />
      )}
    </article>
  );
}

function RowEditor({ draft, group, onSave, onCancel }) {
  const members = groupMembers(group);
  const [values, setValues] = useState(() => ({
    kind: draft.kind === 'SKIP' ? 'EXPENSE' : draft.kind || 'EXPENSE',
    date: draft.date || '',
    description: draft.description || '',
    notes: draft.notes || '',
    amount: draft.amount || '',
    currency: draft.currency || group.base_currency,
    fx_rate: draft.fx_rate || '',
    paid_by: draft.paid_by || draft.from_user || '',
    to_user: draft.to_user || '',
    split_type: draft.split_type || 'EQUAL',
    splits: Object.fromEntries((draft.splits || []).filter((s) => s.user_id).map((s) => [s.user_id, s.value ?? ''])),
  }));
  const set = (changes) => setValues((v) => ({ ...v, ...changes }));
  const foreign = values.currency !== group.base_currency;
  const present = values.date ? members.filter((u) => isMemberOn(group, u.id, values.date)) : members;

  const submit = (e) => {
    e.preventDefault();
    const common = {
      kind: values.kind, date: values.date, amount: values.amount, currency: values.currency,
      fx_rate: foreign ? values.fx_rate || null : null,
    };
    if (values.kind === 'SETTLEMENT') {
      onSave({ ...common, from_user: Number(values.paid_by), to_user: Number(values.to_user), note: values.notes });
    } else {
      onSave({
        ...common,
        description: values.description,
        notes: values.notes,
        paid_by: Number(values.paid_by),
        split_type: values.split_type,
        splits: Object.entries(values.splits).map(([userId, value]) => ({
          user_id: Number(userId), value: values.split_type === 'EQUAL' ? null : value,
        })),
      });
    }
  };

  const toggle = (id) => {
    const next = { ...values.splits };
    if (id in next) delete next[id];
    else next[id] = '';
    set({ splits: next });
  };

  return (
    <form className={styles.editor} onSubmit={submit}>
      <div className={ui.row} role="radiogroup" aria-label="Record as">
        {[['EXPENSE', 'Expense'], ['SETTLEMENT', 'Payment between two people']].map(([kind, label]) => (
          <label key={kind} className={ui.row}>
            <input type="radio" name="kind" checked={values.kind === kind} onChange={() => set({ kind })} /> {label}
          </label>
        ))}
      </div>
      <div className={styles.editorGrid}>
        <label className={ui.field}><span className={ui.label}>Date</span>
          <input type="date" className={ui.input} value={values.date} required onChange={(e) => set({ date: e.target.value })} />
        </label>
        <label className={ui.field}><span className={ui.label}>Amount</span>
          <input className={ui.input} value={values.amount} required inputMode="decimal" onChange={(e) => set({ amount: e.target.value })} />
        </label>
        <label className={ui.field}><span className={ui.label}>Currency</span>
          <input className={ui.input} value={values.currency} maxLength={3} required
            onChange={(e) => set({ currency: e.target.value.toUpperCase() })} />
        </label>
        {foreign && (
          <label className={ui.field}><span className={ui.label}>Rate to {group.base_currency}</span>
            <input className={ui.input} value={values.fx_rate} inputMode="decimal" onChange={(e) => set({ fx_rate: e.target.value })} />
          </label>
        )}
      </div>
      {values.kind === 'EXPENSE' && (
        <label className={ui.field}><span className={ui.label}>Description</span>
          <input className={ui.input} value={values.description} required onChange={(e) => set({ description: e.target.value })} />
        </label>
      )}
      <div className={styles.editorGrid}>
        <label className={ui.field}><span className={ui.label}>{values.kind === 'EXPENSE' ? 'Paid by' : 'Who paid'}</span>
          <select className={ui.input} value={values.paid_by} required onChange={(e) => set({ paid_by: e.target.value })}>
            <option value="">Choose…</option>
            {members.map((u) => <option key={u.id} value={u.id}>{personName(u)}</option>)}
          </select>
        </label>
        {values.kind === 'SETTLEMENT' ? (
          <label className={ui.field}><span className={ui.label}>Paid to</span>
            <select className={ui.input} value={values.to_user} required onChange={(e) => set({ to_user: e.target.value })}>
              <option value="">Choose…</option>
              {members.map((u) => <option key={u.id} value={u.id}>{personName(u)}</option>)}
            </select>
          </label>
        ) : (
          <label className={ui.field}><span className={ui.label}>Split</span>
            <select className={ui.input} value={values.split_type} onChange={(e) => set({ split_type: e.target.value })}>
              {Object.entries(SPLIT_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>
        )}
      </div>
      {values.kind === 'EXPENSE' && (
        <fieldset className={styles.splitBox}>
          <legend className={ui.label}>Between (members on this date)</legend>
          {present.map((u) => (
            <div key={u.id} className={ui.spread}>
              <label className={ui.row}>
                <input type="checkbox" checked={u.id in values.splits} onChange={() => toggle(u.id)} /> {personName(u)}
              </label>
              {u.id in values.splits && values.split_type !== 'EQUAL' && (
                <input className={`${ui.input} ${styles.smallInput}`} value={values.splits[u.id]} inputMode="decimal"
                  aria-label={`Value for ${personName(u)}`}
                  onChange={(e) => set({ splits: { ...values.splits, [u.id]: e.target.value } })} />
              )}
            </div>
          ))}
        </fieldset>
      )}
      <label className={ui.field}><span className={ui.label}>Notes</span>
        <input className={ui.input} value={values.notes} onChange={(e) => set({ notes: e.target.value })} />
      </label>
      <div className={ui.row}>
        <button type="submit" className={ui.primary}>Approve with these values</button>
        <button type="button" className={ui.button} onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
