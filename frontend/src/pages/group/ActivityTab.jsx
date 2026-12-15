import ui from '../../styles/ui.module.css';
import styles from './group.module.css';
import { useApi } from '../../utils/useApi';
import { ErrorBox, Loading } from '../../components/Common';
import { formatDateTime, personName } from '../../utils/format';
import { useGroup } from './GroupLayout';

const FIELD_NAMES = {
  description: 'description', amount: 'amount', currency: 'currency', date: 'date', notes: 'notes',
  fx_rate: 'exchange rate', split_type: 'split', note: 'note', joined_on: 'join date', left_on: 'leave date',
  role: 'role',
};

// What an edit changed, from the before/after snapshots in the audit log.
function changes(event) {
  if (event.verb !== 'UPDATED' || !event.before || !event.after) return [];
  return Object.keys(FIELD_NAMES)
    .filter((key) => key in event.before && JSON.stringify(event.before[key]) !== JSON.stringify(event.after[key]))
    .map((key) => `${FIELD_NAMES[key]}: ${event.before[key] ?? '—'} → ${event.after[key] ?? '—'}`)
    .concat(
      event.before.shares && JSON.stringify(event.before.shares) !== JSON.stringify(event.after.shares)
        ? ['who paid and who shares']
        : [],
    );
}

export default function ActivityTab() {
  const { group } = useGroup();
  const { data, error } = useApi(`/groups/${group.id}/activity/?limit=200`);

  if (error) return <ErrorBox error={error} />;
  if (!data) return <Loading />;

  return (
    <div className={ui.card}>
      <h2 className={ui.sectionTitle}>Activity</h2>
      {data.length === 0 && <p className={ui.empty}>No activity yet.</p>}
      <ul className={ui.list}>
        {data.map((event) => {
          const diff = changes(event);
          return (
            <li key={event.id} className={ui.listItem} style={{ display: 'block' }}>
              <div>
                <strong>{event.actor ? personName(event.actor) : 'Someone'}</strong> {event.summary}
              </div>
              {diff.length > 0 && (
                <ul className={styles.diff}>
                  {diff.map((line) => <li key={line}>{line}</li>)}
                </ul>
              )}
              <div className={ui.hint}>{formatDateTime(event.created_at)}</div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
