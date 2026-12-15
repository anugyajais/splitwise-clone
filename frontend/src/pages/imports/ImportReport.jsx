import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import ui from '../../styles/ui.module.css';
import styles from './imports.module.css';
import { useApi } from '../../utils/useApi';
import { ErrorBox, Loading } from '../../components/Common';
import { formatDateTime, groupMembers } from '../../utils/format';
import { useGroup } from '../group/GroupLayout';
import { CODE_LABELS, STATUS_LABELS, describeValues, statusBadge } from './importText';
import { RawCells } from './RowCard';

const FILTERS = [
  ['all', 'All rows'],
  ['problems', 'Rows with problems'],
  ['decided', 'Decided by a person'],
  ['skipped', 'Left out'],
];

export default function ImportReport() {
  const { batchId } = useParams();
  const { group } = useGroup();
  const { data: report, error } = useApi(`/imports/${batchId}/report/`);
  const [filter, setFilter] = useState('all');
  const [open, setOpen] = useState(null);

  if (error) return <ErrorBox error={error} />;
  if (!report) return <Loading />;

  const peopleById = Object.fromEntries(groupMembers(group).map((u) => [u.id, u]));
  const { batch, summary } = report;
  const rows = report.rows.filter((row) => {
    if (filter === 'problems') return row.anomalies.length > 0;
    if (filter === 'decided') return Boolean(row.decided_by);
    if (filter === 'skipped') return row.final?.kind === 'SKIP' || row.status === 'REJECTED';
    return true;
  });

  const downloadJson = () => {
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `import-${batch.id}-report.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className={ui.stack}>
      <div className={ui.spread}>
        <div>
          <h2 className={ui.sectionTitle}>Import report: {batch.filename}</h2>
          <p className={ui.muted}>
            Uploaded by {batch.uploaded_by}, {formatDateTime(batch.created_at)}.{' '}
            {batch.committed_at
              ? `Committed by ${batch.committed_by}, ${formatDateTime(batch.committed_at)}.`
              : batch.status === 'DISCARDED' ? 'Discarded; nothing was added.' : 'Still in review; nothing added yet.'}
          </p>
        </div>
        <div className={ui.row}>
          {batch.status === 'REVIEW' && (
            <Link to={`/groups/${group.id}/imports/${batch.id}`} className={ui.button}>Back to review</Link>
          )}
          <button type="button" className={ui.button} onClick={downloadJson}>Download JSON</button>
        </div>
      </div>

      <section className={ui.card}>
        <h3 className={ui.sectionTitle}>Summary</h3>
        <div className={ui.row}>
          <span className={ui.badge}>{summary.rows} rows</span>
          {Object.entries(summary.by_status).map(([status, count]) => (
            <span key={status} className={statusBadge(status, ui)}>{count} {STATUS_LABELS[status].toLowerCase()}</span>
          ))}
          <span className={ui.badge}>{summary.automatic_fixes} automatic fixes</span>
        </div>
        {Object.keys(summary.by_code).length > 0 && (
          <div className={ui.tableWrap} style={{ marginTop: '1rem' }}>
            <table className={ui.table}>
              <thead><tr><th>Problem</th><th className={ui.num}>Rows</th></tr></thead>
              <tbody>
                {Object.entries(summary.by_code).map(([code, count]) => (
                  <tr key={code}><td>{CODE_LABELS[code] || code}</td><td className={ui.num}>{count}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {(report.date_runs.length > 0 || report.name_matches.length > 0) && (
        <section className={ui.card}>
          <h3 className={ui.sectionTitle}>Decisions for the whole file</h3>
          {report.date_runs.length > 0 && (
            <ul className={ui.list}>
              {report.date_runs.map((run) => (
                <li key={run.id} className={ui.listItem}>
                  Lines {run.first_line}–{run.last_line}: dates read as {run.format === 'MDY' ? 'month/day' : 'day/month'}
                  {run.approved_by_name
                    ? ` (confirmed by ${run.approved_by_name}, ${formatDateTime(run.approved_at)})`
                    : run.needs_approval ? ' (not confirmed)' : ' (clear from the dates)'}
                </li>
              ))}
            </ul>
          )}
          {report.name_matches.length > 0 && (
            <ul className={ui.list}>
              {report.name_matches.map((match) => (
                <li key={match.raw_name} className={ui.listItem}>
                  <code>{match.raw_name}</code> means {match.member}
                  {match.saved_by && ` (saved by ${match.saved_by}, ${formatDateTime(match.saved_at)})`}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <section>
        <div className={ui.tabs} role="tablist" aria-label="Filter rows">
          {FILTERS.map(([key, label]) => (
            <button key={key} type="button" role="tab" aria-selected={filter === key}
              className={filter === key ? ui.tabActive : ui.tab} onClick={() => setFilter(key)}>
              {label}
            </button>
          ))}
        </div>
        <div className={ui.tableWrap}>
          <table className={ui.table}>
            <thead>
              <tr><th>Line</th><th>Description</th><th>Problems</th><th>What happened</th><th>Decided by</th></tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <ReportRow key={row.line} row={row} open={open === row.line}
                  onToggle={() => setOpen(open === row.line ? null : row.line)} peopleById={peopleById} />
              ))}
            </tbody>
          </table>
        </div>
        {rows.length === 0 && <p className={ui.empty}>No rows match this filter.</p>}
      </section>
    </div>
  );
}

function ReportRow({ row, open, onToggle, peopleById }) {
  return (
    <>
      <tr>
        <td>
          <button type="button" className={ui.ghost} aria-expanded={open} onClick={onToggle}>{row.line}</button>
        </td>
        <td>{row.raw.description || <span className={ui.muted}>none</span>}</td>
        <td>
          {row.anomalies.map((a, index) => (
            <span key={`${a.code}-${index}`} className={a.handling === 'AUTO' ? ui.badge : ui.badgeWarn} style={{ marginRight: 4 }}>
              {CODE_LABELS[a.code] || a.code}
            </span>
          ))}
        </td>
        <td>
          <span className={statusBadge(row.status, ui)}>{STATUS_LABELS[row.status]}</span> {row.action}
        </td>
        <td>{row.decided_by ? `${row.decided_by}, ${formatDateTime(row.decided_at)}` : '—'}</td>
      </tr>
      {open && (
        <tr>
          <td colSpan={5}>
            <div className={styles.rowGrid}>
              <RawCells raw={row.raw} title="In the file" />
              <div>
                <ul className={styles.problems}>
                  {row.anomalies.map((a, index) => (
                    <li key={`${a.code}-${index}`}>
                      <span className={ui.badge}>{a.handling === 'AUTO' ? 'automatic' : 'reviewed'}</span> {a.message}
                    </li>
                  ))}
                </ul>
                <span className={ui.label}>Result</span>
                <p>{describeValues(row.final, peopleById)}</p>
                {(row.expense_ids.length > 0 || row.settlement_ids.length > 0) && (
                  <p className={ui.hint}>
                    Created {row.expense_ids.map((id) => `expense #${id}`).concat(
                      row.settlement_ids.map((id) => `payment #${id}`)).join(', ')}
                  </p>
                )}
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}
