export const formatMoney = (amount, currency = 'INR') => {
  const value = Number(amount);
  try {
    return new Intl.NumberFormat(currency === 'INR' ? 'en-IN' : 'en-US', {
      style: 'currency',
      currency,
    }).format(value);
  } catch {
    return `${value.toFixed(2)} ${currency}`;
  }
};

export const formatDate = (iso) =>
  iso
    ? new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString('en-IN', {
        day: 'numeric',
        month: 'short',
        year: 'numeric',
      })
    : '';

export const formatDateTime = (iso) =>
  iso
    ? new Date(iso).toLocaleString('en-IN', {
        day: 'numeric',
        month: 'short',
        hour: 'numeric',
        minute: '2-digit',
      })
    : '';

export const todayIso = () => {
  const now = new Date();
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 10);
};

export const personName = (user) => user?.display_name || user?.username || 'Someone';

// Everyone who has ever been in the group, once each, in name order.
export const groupMembers = (group) => {
  const seen = new Map();
  for (const m of group?.memberships || []) seen.set(m.user.id, m.user);
  return [...seen.values()].sort((a, b) => personName(a).localeCompare(personName(b)));
};

export const isMemberOn = (group, userId, iso) =>
  (group?.memberships || []).some(
    (m) => m.user.id === userId && m.joined_on <= iso && (!m.left_on || iso <= m.left_on),
  );

export const SPLIT_LABELS = {
  EQUAL: 'Equally',
  EXACT: 'Exact amounts',
  PERCENTAGE: 'Percentages',
  SHARES: 'Shares',
};
