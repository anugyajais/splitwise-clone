import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import Layout from './components/Layout';
import Login from './pages/Login';
import Groups from './pages/Groups';
import Account from './pages/Account';
import InviteAccept from './pages/InviteAccept';
import GroupLayout from './pages/group/GroupLayout';
import BalancesTab from './pages/group/BalancesTab';
import ExpensesTab from './pages/group/ExpensesTab';
import ExpenseForm from './pages/group/ExpenseForm';
import SettleForm from './pages/group/SettleForm';
import ActivityTab from './pages/group/ActivityTab';
import MembersTab from './pages/group/MembersTab';
import ImportsTab from './pages/imports/ImportsTab';
import ImportReview from './pages/imports/ImportReview';
import ImportReport from './pages/imports/ImportReport';
import { session } from './utils/api';

// Send signed-out visitors to the login page, then back to where they were going.
function ProtectedRoute({ children }) {
  const location = useLocation();
  if (!session.isLoggedIn()) {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }
  return children;
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<Login mode="login" />} />
        <Route path="/signup" element={<Login mode="signup" />} />
        <Route path="/invite/:token" element={<InviteAccept />} />

        <Route path="/" element={<ProtectedRoute><Layout /></ProtectedRoute>}>
          <Route index element={<Groups />} />
          <Route path="account" element={<Account />} />
          <Route path="groups/:groupId" element={<GroupLayout />}>
            <Route index element={<BalancesTab />} />
            <Route path="expenses" element={<ExpensesTab />} />
            <Route path="expenses/new" element={<ExpenseForm />} />
            <Route path="expenses/:expenseId/edit" element={<ExpenseForm />} />
            <Route path="settle" element={<SettleForm />} />
            <Route path="settlements/:settlementId/edit" element={<SettleForm />} />
            <Route path="activity" element={<ActivityTab />} />
            <Route path="members" element={<MembersTab />} />
            <Route path="imports" element={<ImportsTab />} />
            <Route path="imports/:batchId" element={<ImportReview />} />
            <Route path="imports/:batchId/report" element={<ImportReport />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
