import { useState } from 'react';
import { Link, Navigate, useNavigate, useParams } from 'react-router-dom';
import ui from '../styles/ui.module.css';
import { apiCall, session } from '../utils/api';
import { useApi } from '../utils/useApi';
import { ErrorBox, Loading } from '../components/Common';
import { formatDate, personName } from '../utils/format';

export default function InviteAccept() {
  const { token } = useParams();
  const loggedIn = session.isLoggedIn();
  const { data: invite, error, loading } = useApi(loggedIn ? `/invites/${token}/` : null);
  const [joinError, setJoinError] = useState('');
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  if (!loggedIn) {
    return <Navigate to={`/signup?next=${encodeURIComponent(`/invite/${token}`)}`} replace />;
  }

  const join = async () => {
    setBusy(true);
    setJoinError('');
    try {
      const result = await apiCall(`/invites/${token}/accept/`, 'POST');
      navigate(`/groups/${result.group_id}`);
    } catch (err) {
      setJoinError(err.message);
      setBusy(false);
    }
  };

  return (
    <div className={ui.page} style={{ maxWidth: 520 }}>
      <h1 className={ui.title}>Join a group</h1>
      {loading && <Loading />}
      <ErrorBox error={error && 'This invite link is not valid. Ask for a new one.'} />
      {invite && (
        <div className={ui.card}>
          <p style={{ marginTop: 0 }}>
            <strong>{personName(invite.created_by)}</strong> invited you to <strong>{invite.group_name}</strong>.
          </p>
          <p className={`${ui.muted} ${ui.small}`}>The link expires on {formatDate(invite.expires_at)}.</p>
          <ErrorBox error={invite.problem || joinError} />
          {invite.problem ? (
            <Link className={ui.button} to={`/groups/${invite.group_id}`}>Go to the group</Link>
          ) : (
            <button type="button" className={ui.primary} onClick={join} disabled={busy}>
              Join {invite.group_name}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
