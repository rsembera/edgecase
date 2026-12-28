"""
EdgeCase Billing Calculations

Pure functions for statement totals, guardian splits, payment
application, and pro-rata tax. Extracted from web/blueprints/statements.py
so the money logic is testable without a Flask request context
(CODE_REVIEW.md M1: the previous float arithmetic accumulated rounding
error and needed a `<= 0.01` fudge to decide when a balance was paid).

All arithmetic is Decimal via core.money; callers convert to floats for
storage with money_float().
"""

from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from core.money import dec, quantize_cents, to_cents


def entry_fee(entry: Dict[str, Any]) -> Decimal:
    """Billable fee for an entry, with legacy fallbacks per class."""
    fee = dec(entry.get('fee'))
    if fee:
        return quantize_cents(fee)
    if entry.get('class') == 'item':
        return quantize_cents(dec(entry.get('base_price')))
    if entry.get('class') == 'absence':
        return quantize_cents(dec(entry.get('base_fee')))
    return Decimal('0.00')


def line_tax(fee, base) -> Decimal:
    """The tax in one line. It has the sign of the line: a credit with tax
    on it gives tax back. A base on the wrong side of the fee means no tax,
    not tax of the opposite sign."""
    fee = quantize_cents(dec(fee))
    tax = quantize_cents(fee - quantize_cents(dec(base)))
    return min(Decimal('0.00'), tax) if fee < 0 else max(Decimal('0.00'), tax)


def entry_tax(entry: Dict[str, Any]) -> Decimal:
    """Tax portion of an entry's fee; negative on a credit."""
    fee = entry_fee(entry)
    cls = entry.get('class')
    if cls == 'session':
        base = dec(entry.get('base_fee'))
    elif cls == 'absence':
        base = dec(entry.get('base_fee')) or dec(entry.get('base_price'))
    elif cls == 'item':
        base = dec(entry.get('base_price'))
    else:
        return Decimal('0.00')
    return line_tax(fee, base)


def compute_statement_totals(entries: List[Dict[str, Any]]) -> Tuple[Decimal, Decimal]:
    """Statement total and total tax across billable entries."""
    total = Decimal('0.00')
    total_tax = Decimal('0.00')
    for e in entries:
        total += entry_fee(e)
        total_tax += entry_tax(e)
    return total, total_tax


def guardian1_percent(profile: Dict[str, Any]) -> Decimal:
    """The first guardian's share, in percent.

    0 is a real answer (the second guardian pays everything). Only a missing
    share, or a profile where neither has one, falls back to 100.
    """
    share = profile.get('guardian1_pays_percent')
    if share is None or share == '':
        return Decimal(100)
    if not dec(share) and not dec(profile.get('guardian2_pays_percent') or 0):
        return Decimal(100)
    return dec(share)


def item_shares_problem(fee, guardian1, guardian2) -> Optional[str]:
    """What is wrong with an item's guardian shares, or None. Both blank
    means the profile's percentages apply."""
    if guardian1 is None and guardian2 is None:
        return None
    if guardian1 is None or guardian2 is None:
        return "Enter both guardians' shares, or leave both blank."
    if to_cents(dec(guardian1) + dec(guardian2)) != to_cents(dec(fee)):
        return (f"The guardians' shares add up to "
                f"{quantize_cents(dec(guardian1) + dec(guardian2))}, but the item "
                f"is {quantize_cents(dec(fee))}. Enter the split again.")
    return None


def line_shares(entry: Dict[str, Any], g1_percent) -> Tuple[Tuple[Decimal, Decimal], ...]:
    """One line divided between two guardians: ((fee, base), (fee, base)).

    An item with its own shares uses those; anything else is split by
    percentage. Guardian 2 always gets the exact remainder, of the fee and of
    the base before tax, so both columns of the two statements add up to the
    line. Odd cents go to guardian 2.
    """
    fee = entry_fee(entry)
    base = fee - entry_tax(entry)
    if entry.get('class') == 'item' and entry.get('guardian1_amount') is not None:
        g1_fee = quantize_cents(dec(entry.get('guardian1_amount')))
        g2_fee = quantize_cents(dec(entry.get('guardian2_amount')))
        g1_base = quantize_cents(g1_fee * base / fee) if fee else g1_fee
    else:
        def share(amount):
            part = quantize_cents(amount * g1_percent / 100)
            # Guardian 1's share never exceeds the line. The comparison
            # follows the line's SIGN: items may be negative, and a bare
            # min() on a credit hands guardian 1 all of it.
            return min(part, amount) if amount >= 0 else max(part, amount)
        g1_fee, g1_base = share(fee), share(base)
        g2_fee = fee - g1_fee
    return (g1_fee, g1_base), (g2_fee, base - g1_base)


def payer_lines(entries: List[Dict[str, Any]],
                profile: Dict[str, Any]) -> Dict[int, List[Tuple[Decimal, Decimal]]]:
    """Each guardian's (fee, base) for every entry, in the order given.

    The one place a guardian's share is worked out. The statement's amounts,
    its PDF and the tax in its payments all come from here.
    """
    if not (profile.get('has_guardian2') and profile.get('guardian2_name')):
        # A sole guardian pays everything, whatever split an item still holds
        # from when there were two (CODE_REVIEW.md H3).
        return {1: [(entry_fee(e), entry_fee(e) - entry_tax(e)) for e in entries]}
    percent = guardian1_percent(profile)
    pairs = [line_shares(e, percent) for e in entries]
    return {1: [first for first, _ in pairs], 2: [second for _, second in pairs]}


def split_guardian_amounts(entries: List[Dict[str, Any]],
                           profile: Dict[str, Any],
                           total: Decimal) -> List[Tuple[int, Decimal]]:
    """What each guardian owes on a minor's statement.

    Returns (guardian_number, amount) pairs. Guardian 1 is always present,
    even at 0 due, to carry the billing relationship; guardian 2 only when
    their amount isn't zero. Amounts are not floored at zero: with credits, a
    net-negative share is a real position, and flooring it would break the
    guarantee that the portions add up to the statement.
    """
    lines = payer_lines(entries, profile)
    if 2 not in lines:
        return [(1, quantize_cents(total))]
    portions = []
    for number, shares in lines.items():
        amount = quantize_cents(sum((fee for fee, _ in shares), Decimal('0.00')))
        if number == 1 or to_cents(amount) != 0:
            portions.append((number, amount))
    return portions


def apply_payment(amount_due, amount_paid, payment_amount) -> Tuple[Decimal, Decimal, str]:
    """Apply a payment (negative = refund) to a portion.

    Returns (new_amount_paid, amount_owing, status) where status is
    'paid' when the owing balance is exactly zero cents or less —
    no floating-point fudge required.
    """
    new_paid = quantize_cents(dec(amount_paid) + dec(payment_amount))
    owing = quantize_cents(dec(amount_due) - new_paid)
    status = 'paid' if to_cents(owing) <= 0 else 'partial'
    return new_paid, owing, status


def prorata_tax(payment_amount, statement_tax, statement_total) -> Decimal:
    """Tax portion of a payment, pro-rated against the statement.

    Used for both payments (tax collected) and refunds (tax reversed —
    CODE_REVIEW.md L11). Returns 0 when the statement has no tax.

    Rounds on its own, so several payments can miss the statement's tax by a
    cent. AllocationMixin.allocation_tax corrects for that; use it when
    recording.

    MUST be computed per allocation, not once on a payment total: two
    statements settled by one payment can carry different tax rates, and
    a single call against a combined total would be silently wrong.
    """
    total = dec(statement_total)
    tax = dec(statement_tax)
    if to_cents(total) <= 0 or to_cents(tax) == 0:
        return Decimal('0.00')
    return quantize_cents(dec(payment_amount) * tax / total)


def propose_allocation(portions: List[Dict[str, Any]],
                       payment_amount) -> Tuple[List[Tuple[int, Decimal]], Decimal]:
    """Split a payment across open portions, oldest statement first.

    `portions` comes from get_client_outstanding_portions (already ordered
    oldest first and scoped to one payer). Returns a (portion_id, amount)
    pair for EVERY portion given — zero where nothing reaches it, so the
    UI can render the full picture — plus the unallocated remainder.

    Oldest-first is the standard default and matches what a client
    believes they are paying off. The remainder is never forced onto the
    last portion: overpaying a portion would make amount_paid exceed
    amount_due and corrupt every outstanding calculation downstream. It
    is returned as a remainder for the caller to hold as credit.
    """
    remaining = quantize_cents(payment_amount)
    proposed: List[Tuple[int, Decimal]] = []

    for portion in portions:
        owing = quantize_cents(
            dec(portion['amount_due']) - dec(portion['amount_paid']))
        if to_cents(owing) <= 0 or to_cents(remaining) <= 0:
            proposed.append((portion['id'], Decimal('0.00')))
            continue
        take = owing if owing < remaining else remaining
        proposed.append((portion['id'], quantize_cents(take)))
        remaining = quantize_cents(remaining - take)

    return proposed, remaining
