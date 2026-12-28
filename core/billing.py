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


def split_guardian_amounts(entries: List[Dict[str, Any]],
                           profile: Dict[str, Any],
                           total: Decimal) -> List[Tuple[int, Decimal]]:
    """Compute guardian portions for a minor's statement.

    Items with explicit guardian amounts use those; everything else is
    split by guardian1_pays_percent, with guardian 2 receiving the EXACT
    remainder (so the portions always sum to the percentage total —
    odd cents go to guardian 2 by construction).

    Returns a list of (guardian_number, amount) with amount > 0, except
    guardian 1 is always present (even at 0 due) to carry the billing
    relationship.
    """
    has_g2 = bool(profile.get('has_guardian2') and profile.get('guardian2_name'))

    if not has_g2:
        # Single guardian pays the full statement amount; the percent
        # field is hidden in the UI in this case (CODE_REVIEW.md H3).
        return [(1, quantize_cents(total))]

    g1_percent = guardian1_percent(profile)

    g1_explicit = Decimal('0.00')
    g2_explicit = Decimal('0.00')
    g1_from_percent = Decimal('0.00')
    g2_from_percent = Decimal('0.00')

    for e in entries:
        if e.get('class') == 'item' and e.get('guardian1_amount') is not None:
            g1_explicit += quantize_cents(dec(e.get('guardian1_amount')))
            g2_explicit += quantize_cents(dec(e.get('guardian2_amount')))
        else:
            # Split PER LINE ITEM so the itemized statement PDFs (which
            # show each guardian's share per line) sum to exactly these
            # portion amounts. Guardian 2 gets the exact remainder of
            # each line, so g1 + g2 always equals the line fee.
            fee = entry_fee(e)
            g1_line = quantize_cents(fee * g1_percent / 100)
            # Sanity clamp: guardian 1's share never exceeds the line. The
            # comparison has to follow the line's SIGN — items may be
            # negative (the item form's "Use negative amounts for credits"),
            # and a bare min() on a credit line hands guardian 1 the whole
            # amount instead of their percentage, so a $100 charge splits
            # 50/50 but a $100 credit does not.
            g1_line = min(g1_line, fee) if fee >= 0 else max(g1_line, fee)
            g1_from_percent += g1_line
            g2_from_percent += fee - g1_line

    g1_amount = quantize_cents(g1_explicit + g1_from_percent)
    # Not floored at zero: once credits exist, a net-negative share is a
    # real position (guardian 2 is owed money), and flooring it would break
    # the guarantee that the portions sum to the statement total.
    g2_amount = quantize_cents(g2_explicit + g2_from_percent)

    portions = [(1, g1_amount)]
    if to_cents(g2_amount) != 0:
        portions.append((2, g2_amount))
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
