// A preview of the server's split calculation (backend/expenses/money.py), so the
// form can show each person's share and whether the split adds up while typing.
// The server is the authority: it recalculates everything when the expense is saved.

const SCALE = 10000n; // weights keep up to 4 decimal places

// "1,234.5" -> 123450n paise; null if it isn't an amount.
export const toPaise = (text) => {
  const clean = String(text ?? '').replace(/,/g, '').trim();
  if (!/^-?\d+(\.\d{1,2})?$/.test(clean)) return null;
  const negative = clean.startsWith('-');
  const [whole, fraction = ''] = clean.replace('-', '').split('.');
  const paise = BigInt(whole) * 100n + BigInt(fraction.padEnd(2, '0'));
  return negative ? -paise : paise;
};

const toWeight = (text) => {
  const clean = String(text ?? '').trim();
  if (!/^\d+(\.\d{1,4})?$/.test(clean)) return null;
  const [whole, fraction = ''] = clean.split('.');
  return BigInt(whole) * SCALE + BigInt(fraction.padEnd(4, '0'));
};

export const paiseToText = (paise) => {
  const negative = paise < 0n;
  const abs = negative ? -paise : paise;
  return `${negative ? '-' : ''}${abs / 100n}.${String(abs % 100n).padStart(2, '0')}`;
};

// Largest remainder; ties go to the payer, then the lower user id (DECISIONS.md D7).
export const allocate = (totalPaise, weights, payerId) => {
  const ids = Object.keys(weights).map(Number);
  const sum = ids.reduce((acc, id) => acc + weights[id], 0n);
  if (sum <= 0n) return null;
  const negative = totalPaise < 0n;
  const total = negative ? -totalPaise : totalPaise;
  const floors = {};
  const remainders = {};
  for (const id of ids) {
    const exact = total * weights[id];
    floors[id] = exact / sum;
    remainders[id] = exact % sum;
  }
  let left = total - ids.reduce((acc, id) => acc + floors[id], 0n);
  const order = [...ids].sort((a, b) => {
    if (remainders[a] !== remainders[b]) return remainders[b] > remainders[a] ? 1 : -1;
    if ((a === payerId) !== (b === payerId)) return a === payerId ? -1 : 1;
    return a - b;
  });
  for (const id of order) {
    if (left <= 0n) break;
    floors[id] += 1n;
    left -= 1n;
  }
  return Object.fromEntries(ids.map((id) => [id, negative ? -floors[id] : floors[id]]));
};

// Returns { shares: {userId: paise} | null, problem: string | null }.
export const previewSplit = (splitType, amountText, entries, payerId) => {
  const total = toPaise(amountText);
  if (total === null || total === 0n) return { shares: null, problem: 'Enter the amount.' };
  if (!entries.length) return { shares: null, problem: 'Choose who to split with.' };

  if (splitType === 'EQUAL') {
    return { shares: allocate(total, Object.fromEntries(entries.map((e) => [e.userId, 1n])), payerId), problem: null };
  }
  if (splitType === 'EXACT') {
    const amounts = entries.map((e) => toPaise(e.value));
    if (amounts.some((a) => a === null)) return { shares: null, problem: 'Enter an amount for everyone.' };
    const entered = amounts.reduce((acc, a) => acc + a, 0n);
    const shares = Object.fromEntries(entries.map((e, i) => [e.userId, amounts[i]]));
    if (entered !== total) {
      const gap = total - entered;
      const text = gap > 0n ? `${paiseToText(gap)} left to assign` : `${paiseToText(-gap)} too much`;
      return { shares, problem: `The amounts add up to ${paiseToText(entered)}: ${text}.` };
    }
    return { shares, problem: null };
  }
  const weights = entries.map((e) => toWeight(e.value));
  if (weights.some((w) => w === null)) {
    return { shares: null, problem: `Enter a ${splitType === 'PERCENTAGE' ? 'percentage' : 'share'} for everyone.` };
  }
  const sum = weights.reduce((acc, w) => acc + w, 0n);
  if (splitType === 'PERCENTAGE' && sum !== 100n * SCALE) {
    const shown = Number(sum) / Number(SCALE);
    return { shares: null, problem: `The percentages add up to ${shown}%, not 100%.` };
  }
  if (sum === 0n) return { shares: null, problem: 'The shares must add up to more than zero.' };
  return {
    shares: allocate(total, Object.fromEntries(entries.map((e, i) => [e.userId, weights[i]])), payerId),
    problem: null,
  };
};
