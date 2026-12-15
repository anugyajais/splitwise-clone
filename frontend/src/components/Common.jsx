import ui from '../styles/ui.module.css';
import { formatMoney } from '../utils/format';

export function Loading({ label = 'Loading…' }) {
  return (
    <p className={ui.muted} role="status">
      {label}
    </p>
  );
}

export function ErrorBox({ error }) {
  if (!error) return null;
  return (
    <div className={ui.error} role="alert">
      {error}
    </div>
  );
}

// A signed amount: green when someone is owed, red when they owe.
export function Balance({ amount, currency }) {
  const value = Number(amount);
  if (value === 0) return <span className={ui.muted}>settled up</span>;
  return (
    <span className={value > 0 ? ui.positive : ui.negative}>
      {value > 0 ? 'gets back ' : 'owes '}
      {formatMoney(Math.abs(value), currency)}
    </span>
  );
}
