import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, ChevronDown, ChevronRight } from 'lucide-react';
import ui from '../../styles/ui.module.css';
import styles from './group.module.css';
import { useApi } from '../../utils/useApi';
import { Balance, ErrorBox, Loading } from '../../components/Common';
import { formatDate, formatMoney, personName } from '../../utils/format';
import { useMe } from '../../components/Layout';
import { useGroup } from './GroupLayout';

export default function BalancesTab() {
  const { group } = useGroup();
  const { me } = useMe();
  const { data, error } = useApi(`/groups/${group.id}/balances/`);
  const [open, setOpen] = useState(() => new Set());

  if (error) return <ErrorBox error={error} />;
  if (!data) return <Loading />;

  const currency = data.base_currency;
  const mine = data.balances.find((b) => b.user.id === me?.id);
  const toggle = (id) => {
    const next = new Set(open);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setOpen(next);
  };

  return (
    <>
      {mine && (
        <div className={`${ui.card} ${styles.summary}`}>
          {Number(mine.net) === 0 ? (
            <span>You're all settled up.</span>
          ) : Number(mine.net) > 0 ? (
            <span>You get back <strong className={ui.positive}>{formatMoney(mine.net, currency)}</strong> in total.</span>
          ) : (
            <span>You owe <strong className={ui.negative}>{formatMoney(-mine.net, currency)}</strong> in total.</span>
          )}
        </div>
      )}

      <section className={ui.card} aria-labelledby="who-pays">
        <h2 id="who-pays" className={ui.sectionTitle}>Who pays whom</h2>
        {data.transfers.length === 0 ? (
          <p className={ui.muted}>Nobody owes anything.</p>
        ) : (
          <ul className={ui.list}>
            {data.transfers.map((t) => (
              <li key={`${t.from_user.id}-${t.to_user.id}`} className={ui.listItem}>
                <span className={ui.row}>
                  <strong>{personName(t.from_user)}</strong>
                  <ArrowRight size={16} aria-label="pays" />
                  <strong>{personName(t.to_user)}</strong>
                </span>
                <span className={ui.row}>
                  <span className={ui.num}>{formatMoney(t.amount, currency)}</span>
                  {group.is_current_member && (
                    <Link className={ui.button}
                      to={`/groups/${group.id}/settle?from=${t.from_user.id}&to=${t.to_user.id}&amount=${t.amount}`}>
                      Record payment
                    </Link>
                  )}
                </span>
              </li>
            ))}
          </ul>
        )}
        <p className={`${ui.hint} ${styles.footnote}`}>
          {data.simplify_debts
            ? 'Debts are simplified so the group needs as few payments as possible.'
            : 'Simplification is off: these are the debts between each pair of people.'}
        </p>
      </section>

      <section className={ui.card} aria-labelledby="balances">
        <h2 id="balances" className={ui.sectionTitle}>Balances</h2>
        <p className={`${ui.hint} ${styles.footnote}`}>Open a name to see every expense and payment behind the number.</p>
        <ul className={ui.list}>
          {data.balances.map((b) => {
            const expanded = open.has(b.user.id);
            const terms = data.breakdown[String(b.user.id)] || [];
            return (
              <li key={b.user.id} className={styles.balanceItem}>
                <button type="button" className={styles.balanceButton} aria-expanded={expanded}
                  aria-controls={`breakdown-${b.user.id}`} onClick={() => toggle(b.user.id)}>
                  <span className={ui.row}>
                    {expanded ? <ChevronDown size={18} aria-hidden="true" /> : <ChevronRight size={18} aria-hidden="true" />}
                    <strong>{personName(b.user)}</strong>
                    {b.user.is_placeholder && <span className={ui.badge}>no account</span>}
                  </span>
                  <Balance amount={b.net} currency={currency} />
                </button>
                {expanded && (
                  <div id={`breakdown-${b.user.id}`}>
                    <Breakdown terms={terms} currency={currency} net={b.net} groupId={group.id} />
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      </section>
    </>
  );
}

function Breakdown({ terms, currency, net, groupId }) {
  if (!terms.length) return <p className={`${ui.muted} ${ui.small}`}>Nothing yet.</p>;
  return (
    <div className={ui.tableWrap}>
      <table className={ui.table}>
        <thead>
          <tr>
            <th>Date</th>
            <th>What</th>
            <th className={ui.num}>Paid</th>
            <th className={ui.num}>Share</th>
            <th className={ui.num}>Effect ({currency})</th>
          </tr>
        </thead>
        <tbody>
          {terms.map((t) => {
            const foreign = t.currency !== currency;
            const link = t.type === 'expense'
              ? `/groups/${groupId}/expenses/${t.id}/edit`
              : `/groups/${groupId}/settlements/${t.id}/edit`;
            return (
              <tr key={`${t.type}-${t.id}`}>
                <td>{formatDate(t.date)}</td>
                <td>
                  <Link to={link} className={ui.link}>{t.description}</Link>
                  {foreign && (
                    <div className={ui.hint}>
                      {formatMoney(t.amount, t.currency)} at {Number(t.fx_rate)} {currency}/{t.currency}
                    </div>
                  )}
                </td>
                <td className={ui.num}>{t.type === 'expense' ? formatMoney(t.paid, t.currency) : '—'}</td>
                <td className={ui.num}>{t.type === 'expense' ? formatMoney(t.owed, t.currency) : '—'}</td>
                <td className={`${ui.num} ${Number(t.base_amount) >= 0 ? ui.positive : ui.negative}`}>
                  {Number(t.base_amount) > 0 ? '+' : ''}{formatMoney(t.base_amount, currency)}
                </td>
              </tr>
            );
          })}
        </tbody>
        <tfoot>
          <tr>
            <td colSpan={4}><strong>Total</strong></td>
            <td className={`${ui.num} ${Number(net) >= 0 ? ui.positive : ui.negative}`}>
              {Number(net) > 0 ? '+' : ''}{formatMoney(net, currency)}
            </td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}
