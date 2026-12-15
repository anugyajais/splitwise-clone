import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Upload } from 'lucide-react';
import ui from '../../styles/ui.module.css';
import { apiUpload } from '../../utils/api';
import { useApi } from '../../utils/useApi';
import { ErrorBox, Loading } from '../../components/Common';
import { formatDateTime, personName } from '../../utils/format';
import { useGroup } from '../group/GroupLayout';

const BATCH_STATUS = { REVIEW: 'In review', COMMITTED: 'Imported', DISCARDED: 'Discarded' };

export default function ImportsTab() {
  const { group, isAdmin } = useGroup();
  const { data: batches, error } = useApi(`/groups/${group.id}/imports/`);
  const [file, setFile] = useState(null);
  const [uploadError, setUploadError] = useState('');
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  const upload = async (e) => {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setUploadError('');
    try {
      const batch = await apiUpload(`/groups/${group.id}/imports/`, file);
      navigate(`/groups/${group.id}/imports/${batch.id}`);
    } catch (err) {
      setUploadError(err.message);
      setBusy(false);
    }
  };

  return (
    <>
      {isAdmin ? (
        <form className={ui.card} onSubmit={upload}>
          <h2 className={ui.sectionTitle}>Import a spreadsheet</h2>
          <p className={ui.hint} style={{ marginTop: 0 }}>
            Upload a CSV with the columns date, description, paid_by, amount, currency, split_type, split_with,
            split_details and notes. Every row is checked; nothing is added until you review it and commit.
          </p>
          <ErrorBox error={uploadError} />
          <div className={ui.row}>
            <input type="file" accept=".csv,text/csv" aria-label="CSV file"
              onChange={(e) => setFile(e.target.files?.[0] || null)} />
            <button type="submit" className={ui.primary} disabled={!file || busy}>
              <Upload size={16} aria-hidden="true" /> {busy ? 'Checking…' : 'Upload and check'}
            </button>
          </div>
        </form>
      ) : (
        <div className={ui.notice}>Only group admins can import. You can still look at past imports.</div>
      )}

      <section className={ui.card} aria-labelledby="past-imports">
        <h2 id="past-imports" className={ui.sectionTitle}>Imports</h2>
        <ErrorBox error={error} />
        {!batches && !error && <Loading />}
        {batches?.length === 0 && <p className={ui.muted}>No imports yet.</p>}
        <ul className={ui.list}>
          {batches?.map((batch) => (
            <li key={batch.id} className={ui.listItem}>
              <div>
                <Link className={ui.link} to={`/groups/${group.id}/imports/${batch.id}`}>
                  <strong>{batch.filename}</strong>
                </Link>
                <div className={ui.hint}>
                  {personName(batch.uploaded_by)} · {formatDateTime(batch.created_at)} ·{' '}
                  {batch.counts.NEEDS_REVIEW ? `${batch.counts.NEEDS_REVIEW} rows to review` : 'nothing to review'}
                </div>
              </div>
              <span className={ui.row}>
                <span className={batch.status === 'REVIEW' ? ui.badgeWarn : ui.badgeOk}>{BATCH_STATUS[batch.status]}</span>
                <Link className={ui.button} to={`/groups/${group.id}/imports/${batch.id}/report`}>Report</Link>
              </span>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
