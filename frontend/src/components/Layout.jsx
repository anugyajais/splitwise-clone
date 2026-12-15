import { createContext, useContext } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import { LogOut, User, Users } from 'lucide-react';
import styles from './Layout.module.css';
import { logout } from '../utils/api';
import { useApi } from '../utils/useApi';
import { personName } from '../utils/format';

const MeContext = createContext({ me: null, reloadMe: () => {} });
// eslint-disable-next-line react-refresh/only-export-components
export const useMe = () => useContext(MeContext);

export default function Layout() {
  const navigate = useNavigate();
  const { data: me, reload: reloadMe } = useApi('/auth/me/');
  const navClass = ({ isActive }) => (isActive ? `${styles.navLink} ${styles.activeLink}` : styles.navLink);

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  return (
    <MeContext.Provider value={{ me, reloadMe }}>
      <div className={styles.container}>
        <aside className={styles.sidebar}>
          <div className={styles.logo}>Shared expenses</div>
          <nav className={styles.nav} aria-label="Main">
            <NavLink to="/" end className={navClass}>
              <Users size={20} aria-hidden="true" />
              <span>Groups</span>
            </NavLink>
            <NavLink to="/account" className={navClass}>
              <User size={20} aria-hidden="true" />
              <span>{me ? personName(me) : 'Account'}</span>
            </NavLink>
          </nav>
          <button type="button" onClick={handleLogout} className={`${styles.navLink} ${styles.logout}`}>
            <LogOut size={20} aria-hidden="true" />
            <span>Log out</span>
          </button>
        </aside>
        <main className={styles.mainContent}>
          <Outlet />
        </main>
      </div>
    </MeContext.Provider>
  );
}
