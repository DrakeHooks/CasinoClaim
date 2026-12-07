"""Read Tao Fortune's prize-entry header without opening the balance menu."""

TAO_HEADER = r"""
if (expected!=='taofortune.com' || signedOut || !/^(?:\/|\/lobby\/?|\/promotions\/?)$/i.test(location.pathname)) return null;
const readouts = '[data-tid="show-balance-entries"],[data-currency="SC" i][data-wallet-field="account-balance"]';
const prize = '#entries-container.prize,.prize.entries,[data-currency="SC" i],[data-wallet-currency="sweepstakes" i]';
const region = headerScope + ',.balance-switcher.is-header,[data-tid="header-balance-switcher"]';
const amounts = new Set();
for (const el of nodes(document, readouts).slice(0,24)) {
    if (!visible(el) || el.closest('form,article,footer,'+modalSelector) ||
        el.closest('[aria-busy="true"],[role="alert"],[data-testid*="promo" i]')) continue;
    const row = el.closest(prize);
    const shell = row?.closest(region);
    if (!shell || !visible(row) || !visible(shell) || row===shell ||
        row.matches('[data-currency="GC" i],[data-currency="TC" i]')) continue;
    // Match the prize counter to its own visible balance-menu indicator.
    // The lobby can also render other players' wins and promotional amounts.
    if (!nodes(row,'[data-tid="open-balances-list"]').some(visible)) continue;
    const raw = clean(el.innerText).replace(/([0-9])\s*\.\s*([0-9])/g,'$1.$2');
    const match = /^(?:SC\s+)?(\d{1,9}|\d{1,3}(?:,\d{3}){1,2})(\.\d{1,2})?(?:\s+SC)?$/i.exec(raw);
    if (!match) continue;
    const value = Number(match[1].replace(/,/g,'') + (match[2] || ''));
    if (Number.isFinite(value) && value<=100000000) amounts.add(value);
}
return amounts.size===1 ? {balance:[...amounts][0]} : amounts.size>1 ? {conflicting:true} : null;
"""
