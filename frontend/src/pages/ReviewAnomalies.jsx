import { useState, useEffect } from 'react';
import { apiCall } from '../utils/api';
import styles from './ReviewAnomalies.module.css';

export default function ReviewAnomalies() {
  const [anomalies, setAnomalies] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    apiCall('/staged-expenses/?status=PENDING')
      .then(setAnomalies)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div style={{ padding: '2rem' }}>Loading flagged data...</div>;
  if (error) {
    return (
      <div className={styles.container} role="alert">
        <h1 style={{ margin: '0 0 0.5rem 0' }}>Review Flagged Data</h1>
        <p style={{ color: 'var(--accent-coral)', fontWeight: 600 }}>Flagged rows couldn't be loaded.</p>
        <p style={{ color: 'var(--text-muted)' }}>{error}</p>
      </div>
    );
  }

  return (
    <div className={styles.container}>
      <header className={styles.header}>
        <div>
          <h1 style={{ margin: '0 0 0.5rem 0' }}>Review Flagged Data</h1>
          <p style={{ margin: 0, color: 'var(--text-muted)' }}>
            Fix the anomalies below to import them into the permanent ledger.
          </p>
        </div>
        <div style={{ background: 'var(--bg-card)', padding: '0.5rem 1rem', borderRadius: '8px', fontWeight: 'bold' }}>
          {anomalies.length} Pending
        </div>
      </header>

      {anomalies.length === 0 ? (
        <div className={styles.emptyState}>
          <h3>All caught up!</h3>
          <p>No more flagged rows to review.</p>
        </div>
      ) : (
        anomalies.map((item) => (
          <AnomalyCard key={item.id} item={item} />
        ))
      )}
    </div>
  );
}

// One flagged row, read-only. Approving, editing and rejecting rows arrives with
// the importer rewrite in Phase 1 (BUILD_PLAN 1.6); the backend has no approval endpoint yet.
function AnomalyCard({ item }) {
  return (
    <div className={styles.anomalyCard}>
      <div className={styles.cardHeader}>
        <strong style={{ color: 'var(--accent-coral)' }}>Row flagged during import</strong>
        <div className={styles.errorTags}>
          {item.anomalies?.errors?.map((err, i) => (
            <span key={i} className={styles.tag}>{err.replace(/_/g, ' ')}</span>
          ))}
        </div>
      </div>

      <div className={styles.cardBody}>
        {/* The row exactly as it appears in the CSV */}
        <div className={styles.rawRow}>
          CSV: {item.raw_date}, {item.raw_description}, {item.raw_paid_by || '(no payer)'}, {item.raw_amount}, {item.raw_currency}
        </div>
        {item.raw_split_with && (
          <p style={{ margin: '0.5rem 0 0', color: 'var(--text-muted)' }}>
            Split {item.raw_split_type ? item.raw_split_type.toLowerCase() : '(no split type)'} with {item.raw_split_with}
            {item.raw_split_details && ` (${item.raw_split_details})`}
          </p>
        )}
        {item.raw_notes && (
          <p style={{ margin: '0.5rem 0 0', color: 'var(--text-muted)' }}>Notes: {item.raw_notes}</p>
        )}

        <button className={styles.resolveBtn} disabled style={{ opacity: 0.5, cursor: 'not-allowed' }}>
          Approve & Import to Ledger
        </button>
        <p style={{ margin: '0.5rem 0 0', fontSize: '0.85rem', color: 'var(--text-muted)' }}>
          Approving rows isn't available yet.
        </p>
      </div>
    </div>
  );
}
