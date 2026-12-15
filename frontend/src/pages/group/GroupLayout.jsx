import { Link, NavLink, Outlet, useOutletContext, useParams } from 'react-router-dom';
import { HandCoins, Plus } from 'lucide-react';
import ui from '../../styles/ui.module.css';
import { useApi } from '../../utils/useApi';
import { ErrorBox, Loading } from '../../components/Common';

// eslint-disable-next-line react-refresh/only-export-components
export const useGroup = () => useOutletContext();

export default function GroupLayout() {
  const { groupId } = useParams();
  const { data: group, error, status, reload } = useApi(`/groups/${groupId}/`);

  if (error) {
    return (
      <div className={ui.page}>
        <ErrorBox error={status === 404 ? "This group doesn't exist, or you're not a member." : error} />
        <Link to="/" className={ui.button}>Back to groups</Link>
      </div>
    );
  }
  if (!group) return <Loading />;

  const isAdmin = group.my_role === 'ADMIN';
  const tab = ({ isActive }) => (isActive ? ui.tabActive : ui.tab);

  return (
    <div className={ui.page}>
      <div className={ui.header}>
        <div>
          <h1 className={ui.title}>{group.name}</h1>
          <p className={ui.subtitle}>
            Balances in {group.base_currency}
            {isAdmin && ' · you are an admin'}
            {!group.is_current_member && ' · you have left this group, so you can look but not change things'}
          </p>
        </div>
        {group.is_current_member && (
          <div className={ui.row}>
            <Link to={`/groups/${group.id}/settle`} className={ui.button}>
              <HandCoins size={18} aria-hidden="true" /> Settle up
            </Link>
            <Link to={`/groups/${group.id}/expenses/new`} className={ui.primary}>
              <Plus size={18} aria-hidden="true" /> Add expense
            </Link>
          </div>
        )}
      </div>

      <nav className={ui.tabs} aria-label="Group sections">
        <NavLink end to={`/groups/${group.id}`} className={tab}>Balances</NavLink>
        <NavLink to={`/groups/${group.id}/expenses`} className={tab}>Expenses</NavLink>
        <NavLink to={`/groups/${group.id}/activity`} className={tab}>Activity</NavLink>
        <NavLink to={`/groups/${group.id}/members`} className={tab}>Members</NavLink>
        <NavLink to={`/groups/${group.id}/imports`} className={tab}>Import</NavLink>
      </nav>

      <Outlet context={{ group, reloadGroup: reload, isAdmin }} />
    </div>
  );
}
