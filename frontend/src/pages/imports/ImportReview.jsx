import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Check } from 'lucide-react';
import ui from '../../styles/ui.module.css';
import styles from './imports.module.css';
import { apiCall } from '../../utils/api';
import { useApi } from '../../utils/useApi';
import { ErrorBox, Loading } from '../../components/Common';
import { formatDate, groupMembers, personName } from '../../utils/format';
import { useGroup } from '../group/GroupLayout';
import RowCard from './RowCard';

const STEPS = [
  ['names', '1. Names'],
  ['dates', '2. Dates'],
  ['rows', '3. Rows'],
  ['commit', '4. Commit'],
];

export default function ImportReview() {
  const { batchId } = useParams();
  const { group, reloadGroup, isAdmin } = useGroup();
  const batch = useApi(`/imports/${batchId}/`);
  const rows = useApi(`/imports/${batchId}/rows/`);
  const names = useApi(`/imports/${batchId}/names/`);
  const [step, setStep] = useState('names');
  const [error, setError] = useState('');

  const reloadAll = () => {
    batch.reload();
    rows.reload();
    names.reload();
  };
  // Run a review action, then refresh everything it may have changed.
  const act = async (fn, { group: groupChanged = false } = {}) => {
    setError('');
    try {
      const result = await fn();
      if (groupChanged) {
        reloadGroup();
        await apiCall(`/imports/${batchId}/reanalyze/`, 'POST');
      }
      reloadAll();
      return result ?? true;
    } catch (err) {
      setError(err.message);
      return false;
    }
  };

  const loadError = batch.error || rows.error || names.error;
  if (loadError) return <ErrorBox error={loadError} />;
  if (!batch.data || !rows.data || !names.data) return <Loading />;

  const open = batch.data.status === 'REVIEW';
  const canAct = open && isAdmin;
  const counts = batch.data.counts;
  const unmatched = names.data.filter((n) => !n.user_id).length;
  const outside = names.data.filter((n) => n.user_id && n.dates_outside_membership.length).length;
  const pendingRuns = batch.data.date_runs.filter((r) => r.needs_approval && !r.approved_by).length;
  const peopleById = Object.fromEntries(groupMembers(group).map((u) => [u.id, u]));
  const badges = {
    names: unmatched + outside,
    dates: pendingRuns,
    rows: counts.NEEDS_REVIEW,
    commit: 0,
  };

  return (
    <>
      <div className={ui.spread} style={{ marginBottom: '1rem' }}>
        <div>
          <h2 className={ui.sectionTitle} style={{ margin: 0 }}>{batch.data.filename}</h2>
          <p className={ui.hint} style={{ margin: '0.25rem 0 0' }}>
            {rows.data.length} rows · {counts.CLEAN + counts.APPROVED} ready · {counts.NEEDS_REVIEW} to review ·{' '}
            {counts.REJECTED} left out{counts.COMMITTED ? ` · ${counts.COMMITTED} imported` : ''}
          </p>
        </div>
        <Link to={`/groups/${group.id}/imports/${batchId}/report`} className={ui.button}>Import report</Link>
      </div>

      {!open && (
        <div className={ui.notice}>
          This import is {batch.data.status === 'COMMITTED' ? 'committed' : 'discarded'}. See the report for the full record.
        </div>
      )}
      {open && !isAdmin && <div className={ui.notice}>Only group admins can review this import.</div>}
      <ErrorBox error={error} />

      <div className={ui.tabs} role="tablist" aria-label="Import steps">
        {STEPS.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={step === key}
            className={step === key ? ui.tabActive : ui.tab} onClick={() => setStep(key)}>
            {label}
            {badges[key] > 0 ? <span className={ui.badgeWarn} style={{ marginLeft: 6 }}>{badges[key]}</span>
              : key !== 'commit' && <Check size={14} aria-label="done" style={{ marginLeft: 6 }} />}
          </button>
        ))}
      </div>

      {step === 'names' && (
        <NamesStep names={names.data} group={group} canAct={canAct} act={act} batchId={batchId} />
      )}
      {step === 'dates' && <DatesStep runs={batch.data.date_runs} canAct={canAct} act={act} batchId={batchId} />}
      {step === 'rows' && (
        <RowsStep rows={rows.data} canAct={canAct} act={act} batchId={batchId} group={group} peopleById={peopleById} />
      )}
      {step === 'commit' && (
        <CommitStep batch={batch.data} canAct={canAct} act={act} groupId={group.id} pendingRuns={pendingRuns} />
      )}
    </>
  );
}

function NamesStep({ names, group, canAct, act, batchId }) {
  const members = groupMembers(group);
  return (
    <section className={ui.card} aria-labelledby="names-title">
      <h3 id="names-title" className={ui.sectionTitle}>Who is who</h3>
      <p className={ui.hint} style={{ marginTop: 0 }}>
        Match every name in the file to a member. Matches are remembered for this group. Exact matches (ignoring
        capitals and spaces) are made for you.
      </p>
      <ul className={ui.list}>
        {names.map((entry) => (
          <NameRow key={entry.key} entry={entry} group={group} members={members} canAct={canAct} act={act} batchId={batchId} />
        ))}
      </ul>
    </section>
  );
}

function NameRow({ entry, group, members, canAct, act, batchId }) {
  const [choice, setChoice] = useState(entry.suggested_user_id ? String(entry.suggested_user_id) : '');
  const [adding, setAdding] = useState(false);
  const [guest, setGuest] = useState({
    display_name: entry.raw_names[0],
    joined_on: entry.first_date || '',
    left_on: entry.last_date || '',
  });
  const matched = members.find((u) => u.id === entry.user_id);
  const periods = matched ? group.memberships.filter((m) => m.user.id === matched.id) : [];
  const post = (body) => act(() => apiCall(`/imports/${batchId}/names/`, 'POST', body), { group: Boolean(body.create) });

  const fixPeriod = () => {
    const period = periods[0];
    const changes = {};
    if (entry.first_date < period.joined_on) changes.joined_on = entry.first_date;
    if (period.left_on && entry.last_date > period.left_on) changes.left_on = entry.last_date;
    return act(() => apiCall(`/groups/${group.id}/members/${period.id}/`, 'PATCH', changes), { group: true });
  };

  return (
    <li className={ui.listItem} style={{ display: 'block' }}>
      <div className={ui.spread}>
        <div>
          <strong>{entry.raw_names.map((n) => `“${n}”`).join(', ')}</strong>
          <div className={ui.hint}>
            Lines {entry.lines.join(', ')}
            {entry.first_date && ` · ${formatDate(entry.first_date)} – ${formatDate(entry.last_date)}`}
          </div>
        </div>
        {matched && (
          <span className={ui.row}>
            <span className={ui.badgeOk}>{personName(matched)}</span>
            <span className={ui.hint}>{{ exact: 'exact', case: 'same name', alias: 'saved match' }[entry.how]}</span>
          </span>
        )}
      </div>

      {matched && entry.dates_outside_membership.length > 0 && (
        <div className={ui.notice} style={{ marginTop: '0.5rem', marginBottom: 0 }}>
          {personName(matched)} appears on {entry.dates_outside_membership.map(formatDate).join(', ')}, outside their
          membership dates.{' '}
          {canAct && periods.length === 1 ? (
            <button type="button" className={ui.button} onClick={fixPeriod}>
              Change membership to cover {formatDate(entry.first_date)} – {formatDate(entry.last_date)}
            </button>
          ) : (
            <Link to={`/groups/${group.id}/members`}>Edit membership dates</Link>
          )}{' '}
          If they really weren't a member then, the rows ask what to do.
        </div>
      )}

      {!matched && canAct && (
        <div className={styles.nameActions}>
          <select className={ui.input} value={choice} onChange={(e) => setChoice(e.target.value)}
            aria-label={`Member for ${entry.raw_names[0]}`}>
            <option value="">Choose a member…</option>
            {members.map((u) => <option key={u.id} value={u.id}>{personName(u)}</option>)}
          </select>
          <button type="button" className={ui.primary} disabled={!choice}
            onClick={() => post({ raw_name: entry.raw_names[0], user_id: Number(choice) })}>
            Match
          </button>
          <span className={ui.hint}>or</span>
          <button type="button" className={ui.button} onClick={() => setAdding(!adding)}>Add as a new member</button>
        </div>
      )}
      {!matched && entry.suggested_user_id && (
        <p className={ui.hint}>Suggested: {personName(members.find((u) => u.id === entry.suggested_user_id))}.</p>
      )}
      {adding && (
        <form className={styles.nameActions}
          onSubmit={(e) => { e.preventDefault(); post({ raw_name: entry.raw_names[0], create: { ...guest, left_on: guest.left_on || null } }); }}>
          <label className={ui.field}>
            <span className={ui.label}>Name</span>
            <input className={ui.input} value={guest.display_name} required
              onChange={(e) => setGuest({ ...guest, display_name: e.target.value })} />
          </label>
          <label className={ui.field}>
            <span className={ui.label}>Member from</span>
            <input type="date" className={ui.input} value={guest.joined_on} required
              onChange={(e) => setGuest({ ...guest, joined_on: e.target.value })} />
          </label>
          <label className={ui.field}>
            <span className={ui.label}>Until</span>
            <input type="date" className={ui.input} value={guest.left_on}
              onChange={(e) => setGuest({ ...guest, left_on: e.target.value })} />
          </label>
          <button type="submit" className={ui.primary}>Add</button>
        </form>
      )}
    </li>
  );
}

function DatesStep({ runs, canAct, act, batchId }) {
  if (!runs.length) return <div className={ui.card}><p className={ui.muted}>Every date in the file is unambiguous.</p></div>;
  const approve = (run, format) =>
    act(() => apiCall(`/imports/${batchId}/runs/${run.id}/approve/`, 'POST', format ? { format } : {}));
  const words = { MDY: 'month first (2/3 = 3 Feb)', DMY: 'day first (2/3 = 2 Mar)' };
  return (
    <section className={ui.card} aria-labelledby="dates-title">
      <h3 id="dates-title" className={ui.sectionTitle}>Date formats</h3>
      <p className={ui.hint} style={{ marginTop: 0 }}>
        The file mixes month-first and day-first dates. Dates such as 15/03 can only be read one way; they decide how
        the dates around them are read. Approve each run once. Unclear dates where the format switches are confirmed
        row by row.
      </p>
      <ul className={ui.list}>
        {runs.map((run) => (
          <li key={run.id} className={ui.listItem} style={{ display: 'block' }}>
            <div className={ui.spread}>
              <div>
                <strong>Lines {run.first_line}–{run.last_line}</strong>: read {words[run.format]}
                <div className={ui.hint}>
                  {run.evidence_lines.length
                    ? `Evidence: lines ${run.evidence_lines.join(', ')}`
                    : 'No date in this run can only be read one way.'}
                  {run.boundary_lines.length > 0 && ` · confirm line ${run.boundary_lines.join(', ')} separately`}
                </div>
              </div>
              {run.approved_by ? (
                <span className={ui.badgeOk}>approved by {run.approved_by_name}</span>
              ) : !run.needs_approval ? (
                <span className={ui.badgeOk}>clear</span>
              ) : canAct ? (
                <span className={ui.row}>
                  <button type="button" className={ui.primary} onClick={() => approve(run)}>Approve</button>
                  <button type="button" className={ui.button}
                    onClick={() => approve(run, run.format === 'MDY' ? 'DMY' : 'MDY')}>
                    Use {run.format === 'MDY' ? 'day' : 'month'} first instead
                  </button>
                </span>
              ) : (
                <span className={ui.badgeWarn}>waiting for approval</span>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function RowsStep({ rows, canAct, act, batchId, group, peopleById }) {
  const [filter, setFilter] = useState('NEEDS_REVIEW');
  const filters = {
    NEEDS_REVIEW: (r) => r.status === 'NEEDS_REVIEW',
    DECIDED: (r) => ['APPROVED', 'REJECTED'].includes(r.status),
    READY: (r) => r.status === 'CLEAN',
    ALL: () => true,
  };
  const labels = { NEEDS_REVIEW: 'Needs review', DECIDED: 'Decided', READY: 'Ready as written', ALL: 'All' };
  const shown = rows.filter(filters[filter]);
  const byLine = Object.fromEntries(rows.map((r) => [r.line_number, r]));
  return (
    <>
      <div className={ui.row} style={{ marginBottom: '1rem' }} role="group" aria-label="Show rows">
        {Object.keys(filters).map((key) => (
          <button key={key} type="button" aria-pressed={filter === key}
            className={filter === key ? ui.primary : ui.button} onClick={() => setFilter(key)}>
            {labels[key]} ({rows.filter(filters[key]).length})
          </button>
        ))}
      </div>
      {shown.length === 0 && <div className={`${ui.card} ${ui.empty}`}>No rows here.</div>}
      {shown.map((row) => (
        <RowCard key={row.id} row={row} byLine={byLine} canAct={canAct} act={act} batchId={batchId}
          group={group} peopleById={peopleById} />
      ))}
    </>
  );
}

function CommitStep({ batch, canAct, act, groupId, pendingRuns }) {
  const navigate = useNavigate();
  const [errors, setErrors] = useState([]);
  const counts = batch.counts;
  const blocked = counts.NEEDS_REVIEW > 0;

  const commit = async () => {
    setErrors([]);
    try {
      await apiCall(`/imports/${batch.id}/commit/`, 'POST');
      navigate(`/groups/${groupId}/imports/${batch.id}/report`);
    } catch (err) {
      setErrors(err.data?.errors || []);
      await act(() => Promise.reject(err));
    }
  };
  const discard = async () => {
    if (!window.confirm('Discard this import? Nothing from it will be added. The rows stay in the report.')) return;
    if (await act(() => apiCall(`/imports/${batch.id}/discard/`, 'POST'))) navigate(`/groups/${groupId}/imports`);
  };

  return (
    <section className={ui.card} aria-labelledby="commit-title">
      <h3 id="commit-title" className={ui.sectionTitle}>Commit</h3>
      <p>
        {counts.CLEAN + counts.APPROVED} rows will be added and {counts.REJECTED} left out. Committing adds them all
        in one go, or nothing at all if any row can't be saved.
      </p>
      {blocked && <div className={ui.notice}>{counts.NEEDS_REVIEW} rows still need a decision (step 3).</div>}
      {pendingRuns > 0 && <div className={ui.notice}>{pendingRuns} date runs still need approval (step 2).</div>}
      {errors.length > 0 && (
        <ul className={ui.error}>
          {errors.map((e) => <li key={e.line}>Line {e.line}: {e.error}</li>)}
        </ul>
      )}
      {canAct && (
        <div className={ui.spread}>
          <button type="button" className={ui.primary} disabled={blocked} onClick={commit}>Commit import</button>
          <button type="button" className={ui.danger} onClick={discard}>Discard import</button>
        </div>
      )}
    </section>
  );
}
