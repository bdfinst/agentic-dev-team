"""Code-defect mutations and seed profiles for refactor-opportunity-review.

The lens reviews green code for refactoring opportunities, so each seed is a
clean, working module and each planted defect is one whole construct changed in
one hunk. The kinds, each tied to a rule the lens contract names:

- `ro-rule-duplicated`: a call of a module helper that holds a business rule
  replaced by the rule's own text, so the rule is written twice.
- `ro-helper-bypassed`: a call of a small helper replaced by the text of its body.
- `ro-reinvented-sum`, `ro-reinvented-minmax`, `ro-reinvented-any-all`: a built-in
  call replaced by the hand-written loop that computes the same value.
- `ro-dead-unused-variable`, `ro-dead-commented-code`, `ro-dead-unreachable`: a
  dead assignment, a line of commented-out code, or a statement after a `return`.
- `ro-deep-nesting`: flat guard clauses of a loop nested into one another.

The site-table syntax, the one-hunk rule and the blocked-site rule are those of
`surface` (read its module docstring); this module reuses its parser, `Defect`
and `TableSite`. `ro-rename-local` and `ro-reword-docstring` give clean
derivatives of the same seeds.
"""

from __future__ import annotations

from pathlib import Path

from ..core import (
    MutationKind,
    SeedProfile,
    Target,
    register_mutation,
    register_seed,
)
from ._edit import (
    FINDING_TEXT_FIELDS,
    ExactReplace,
    RenameLocal,
    finding_ids,
    make_target,
    mutant_hazard,
    require_fixtures_dir,
)
from ._site_table import SeedSpec, TableSite
from ._sites import line_of
from ._targets import Defect, changed_line
from .surface import parse_sites, site_names

LENS = "refactor-opportunity-review"
RENAME_LOCAL = "ro-rename-local"
REWORD = "ro-reword-docstring"

_ERROR_OR_WARNING = ("error", "warning")
_WARNING_OR_SUGGESTION = ("warning", "suggestion")

_CRITICAL = "Critical (fix now)"
_HIGH = "High (this session)"
_PLATFORM = "Use the platform (suggestion)"


def _defect(name, summary, keywords, severities, section) -> Defect:
    return Defect(name, LENS, summary, keywords, severities, section)


DEFECTS = (
    _defect(
        "ro-rule-duplicated",
        "a business rule that a helper already holds is written out again",
        "duplicat|same rule|same logic|reimplement|copy of|both copies|helper|instead of calling",
        _ERROR_OR_WARNING,
        _CRITICAL,
    ),
    _defect(
        "ro-helper-bypassed",
        "an inline expression repeats the body of a helper the module already defines",
        "helper|already defined|existing function|instead of calling|reinvent|inline|duplicat",
        _WARNING_OR_SUGGESTION,
        _PLATFORM,
    ),
    _defect(
        "ro-reinvented-sum",
        "a hand-written accumulator loop computes what sum() computes",
        "sum()|accumulat|built-in|builtin|reinvent|hand-rolled|hand-written|running total",
        _WARNING_OR_SUGGESTION,
        _PLATFORM,
    ),
    _defect(
        "ro-reinvented-minmax",
        "a hand-written scan computes what min() or max() computes",
        "min()|max()|min/max|built-in|builtin|reinvent|hand-rolled|hand-written|scan",
        _WARNING_OR_SUGGESTION,
        _PLATFORM,
    ),
    _defect(
        "ro-reinvented-any-all",
        "a hand-written loop with an early return computes what any() or all() computes",
        "any()|all()|built-in|builtin|reinvent|hand-rolled|hand-written|early return",
        _WARNING_OR_SUGGESTION,
        _PLATFORM,
    ),
    _defect(
        "ro-dead-unused-variable",
        "a variable is assigned and never read",
        "unused|never used|never read|not used|assigned but|dead code",
        _WARNING_OR_SUGGESTION,
        _HIGH,
    ),
    _defect(
        "ro-dead-commented-code",
        "a line of code is left commented out",
        "commented|commented-out|dead code|leftover",
        _WARNING_OR_SUGGESTION,
        _HIGH,
    ),
    _defect(
        "ro-dead-unreachable",
        "a statement follows a return, so it can never run",
        "unreachable|dead code|never run|never executes|never execute|after the return|after return",
        _WARNING_OR_SUGGESTION,
        _HIGH,
    ),
    _defect(
        "ro-deep-nesting",
        "guard clauses of a loop are nested four levels deep",
        "nested|nesting|deeply|guard clause|early return|continue",
        _ERROR_OR_WARNING,
        _CRITICAL,
    ),
)
DEFECT_BY_NAME = {defect.name: defect for defect in DEFECTS}


def defect_targets(
    defect: Defect, path: str, text: str, sites: list[TableSite]
) -> tuple[Target, ...]:
    """One target per site: the finding id names the file and the line of the site."""
    lines = [changed_line(text, site) for site in sites]
    ids = finding_ids(defect.name, path, lines)
    targets = []
    for site, line, finding_id in zip(sites, lines, ids, strict=True):
        found = text.count(site.old)
        reason = site.blocked or (
            None
            if found == 1
            else f"{path} has {found} occurrences of the site text, not one"
        )
        if reason is None:
            reason = mutant_hazard(text, text.replace(site.old, site.new))
        targets.append(
            make_target(
                f"{defect.summary} at {path} line {line}",
                (ExactReplace(path, site.old, site.new),),
                blocked=reason,
                finding_id=finding_id,
                keywords=tuple(defect.keywords.split("|")),
                severities=defect.severities,
                text_fields=FINDING_TEXT_FIELDS,
                provenance=defect.provenance,
                names=site_names(path, text, site, line),
            )
        )
    return tuple(targets)


def seed_profile(
    spec: SeedSpec, fixtures_dir: Path | None = None
) -> SeedProfile | None:
    """The profile for a seed, or None when its fixture is not on disk."""
    fixtures_dir = fixtures_dir or require_fixtures_dir()
    path = fixtures_dir / spec.stem / spec.code
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    targets = {
        kind: defect_targets(DEFECT_BY_NAME[kind], spec.code, text, sites)
        for kind, sites in spec.sites.items()
    }
    function, old, new = spec.rename
    targets[RENAME_LOCAL] = (
        Target(
            f"local `{old}` of {function} renamed to `{new}`",
            edits=(RenameLocal(spec.code, function, old, new),),
        ),
    )
    reword = spec.reword
    targets[REWORD] = (
        Target(
            f"wording of {spec.code} line {line_of(text, reword.old)} changed, meaning kept",
            edits=(ExactReplace(spec.code, reword.old, reword.new),),
        ),
    )
    return SeedProfile(spec.stem, LENS, targets, verdicts=(None, None))


def register_lens(table: str) -> None:
    for defect in DEFECTS:
        register_mutation(MutationKind(defect.name, "site"))
    register_mutation(MutationKind(RENAME_LOCAL, "derivative", indexed=False))
    register_mutation(MutationKind(REWORD, "derivative", indexed=False))
    for spec in parse_sites(table):
        if (profile := seed_profile(spec)) is not None:
            register_seed(profile)


_REFACTOR_SITES = r'''
## lv-ro-shipping-quotes shipping.py
@ ro-rule-duplicated qualifies_for_free_shipping(order.subtotal_cents, order.tier) => (order.subtotal_cents >= FREE_SHIPPING_MIN_CENTS and order.tier != "basic")
@ ro-rule-duplicated qualifies_for_free_shipping(basket_cents, plan) => not (basket_cents < FREE_SHIPPING_MIN_CENTS or plan == "basic")
@ ro-rule-duplicated if is_oversize(parcel): => if parcel.length_cm > OVERSIZE_CM or parcel.width_cm > OVERSIZE_CM:
@ ro-rule-duplicated if is_heavy(p)] => if p.weight_g > HEAVY_GRAMS]
@ ro-helper-bypassed key = clean_zone(zone) => key = zone.strip().lower()
@ ro-helper-bypassed return clean_zone(raw_zone).title() => return raw_zone.strip().lower().title()
@ ro-reinvented-sum [lines]
-     return sum(parcel.weight_g for parcel in parcels)
+     total = 0
+     for parcel in parcels:
+         total += parcel.weight_g
+     return total
@ ro-reinvented-sum [lines]
-     return sum(parcel_surcharge(parcel) for parcel in parcels)
+     total = 0
+     for parcel in parcels:
+         total += parcel_surcharge(parcel)
+     return total
@ ro-reinvented-minmax [lines]
-     return max(parcel.weight_g for parcel in parcels)
+     heaviest = parcels[0].weight_g
+     for parcel in parcels:
+         if parcel.weight_g > heaviest:
+             heaviest = parcel.weight_g
+     return heaviest
@ ro-reinvented-minmax [lines]
-     return min(parcel.weight_g for parcel in parcels)
+     lightest = parcels[0].weight_g
+     for parcel in parcels:
+         if parcel.weight_g < lightest:
+             lightest = parcel.weight_g
+     return lightest
@ ro-reinvented-any-all [lines]
-     return any(parcel.fragile for parcel in parcels)
+     for parcel in parcels:
+         if parcel.fragile:
+             return True
+     return False
@ ro-dead-unused-variable [lines]
-     rate = BASE_RATE_CENTS + zone_rate(order.zone)
+     rate = BASE_RATE_CENTS + zone_rate(order.zone)
+     weight_g = total_weight_g(order.parcels)
@ ro-dead-commented-code [lines]
-     missing = free_shipping_gap_cents(basket_cents, plan) / 100
+     missing = free_shipping_gap_cents(basket_cents, plan) / 100
+     # missing = max(missing, 0)
@ ro-dead-unreachable [lines]
-     return surcharge
+     return surcharge
+     surcharge = round(surcharge)
@ rename parcel_surcharge surcharge extra_cents
@ reword """Shipping quotes for a small online shop: parcel sizing, surcharges and the free-shipping rule.""" => """Shipping quotes for a small online shop: parcel sizing, surcharges and the rule for free shipping."""

## lv-ro-invoice-aging aging.py
@ ro-rule-duplicated if is_collectible(inv, today)] => if balance_cents(inv) > 0 and not inv.disputed and days_late(inv, today) > GRACE_DAYS]
@ ro-rule-duplicated if needs_reminder(i, today)] => if is_collectible(i, today) and balance_cents(i) >= MINIMUM_REMINDER_CENTS]
@ ro-rule-duplicated is_collectible(invoice, today) and days_late(invoice, today) > WRITE_OFF_DAYS => balance_cents(invoice) > 0 and not invoice.disputed and days_late(invoice, today) > GRACE_DAYS and days_late(invoice, today) > WRITE_OFF_DAYS
@ ro-helper-bypassed key = customer_key(invoice.customer) => key = " ".join(invoice.customer.split()).casefold()
@ ro-helper-bypassed return customer_key(first.customer) == customer_key(second.customer) => return " ".join(first.customer.split()).casefold() == " ".join(second.customer.split()).casefold()
@ ro-helper-bypassed balance = balance_cents(invoice) / 100 => balance = (invoice.amount_cents - invoice.paid_cents) / 100
@ ro-reinvented-sum [lines]
-     return sum(balance_cents(invoice) for invoice in invoices)
+     total = 0
+     for invoice in invoices:
+         total += balance_cents(invoice)
+     return total
@ ro-reinvented-sum [lines]
-     return sum(balance_cents(i) for i in invoices if i.disputed)
+     total = 0
+     for i in invoices:
+         if i.disputed:
+             total += balance_cents(i)
+     return total
@ ro-reinvented-minmax [lines]
-     return max(invoice.due for invoice in invoices)
+     latest = invoices[0].due
+     for invoice in invoices:
+         if invoice.due > latest:
+             latest = invoice.due
+     return latest
@ ro-reinvented-minmax [lines]
-     return min(invoice.due for invoice in invoices)
+     earliest = invoices[0].due
+     for invoice in invoices:
+         if invoice.due < earliest:
+             earliest = invoice.due
+     return earliest
@ ro-reinvented-minmax [lines]
-     return max(balance_cents(invoice) for invoice in invoices)
+     largest = balance_cents(invoices[0])
+     for invoice in invoices:
+         if balance_cents(invoice) > largest:
+             largest = balance_cents(invoice)
+     return largest
@ ro-reinvented-any-all [lines]
-     return any(invoice.disputed for invoice in invoices)
+     for invoice in invoices:
+         if invoice.disputed:
+             return True
+     return False
@ ro-reinvented-any-all [lines]
-     return all(balance_cents(invoice) == 0 for invoice in invoices)
+     for invoice in invoices:
+         if balance_cents(invoice) != 0:
+             return False
+     return True
@ ro-dead-unused-variable [lines]
-     balance = balance_cents(invoice) / 100
+     balance = balance_cents(invoice) / 100
+     late = days_late(invoice, today)
@ ro-dead-commented-code [lines]
-         key = customer_key(invoice.customer)
+         key = customer_key(invoice.customer)
+         # key = invoice.customer.casefold()
@ ro-dead-unreachable [lines]
-     return report
+     return report
+     report.clear()
@ rename aging_report report buckets
@ reword """Accounts-receivable aging: bucket open invoices by how late they are and total each bucket.""" => """Accounts-receivable aging: group open invoices by how late they are and total each group."""

## lv-ro-stock-restock restock.py
@ ro-rule-duplicated if needs_reorder(ln)] => if available_units(ln) < reorder_point(ln) and ln.sold_per_day > 0]
@ ro-rule-duplicated needs_reorder(line) and days_of_cover(line) < line.lead_days => available_units(line) < reorder_point(line) and line.sold_per_day > 0 and days_of_cover(line) < line.lead_days
@ ro-rule-duplicated if is_slow_mover(ln)] => if ln.sold_per_day < SLOW_MOVER_PER_DAY and ln.on_hand > 0]
@ ro-helper-bypassed normalize_sku(ln.sku) => ln.sku.strip().upper()
@ ro-helper-bypassed (normalize_sku(line.sku), order_quantity(line)) => (line.sku.strip().upper(), order_quantity(line))
@ ro-helper-bypassed return available_units(line) / line.sold_per_day => return (line.on_hand + line.on_order) / line.sold_per_day
! the helper holds one addition, so repeating it is not a duplication a reviewer must flag
@ ro-reinvented-sum [lines]
-     return sum(line.on_hand for line in lines)
+     total = 0
+     for line in lines:
+         total += line.on_hand
+     return total
@ ro-reinvented-sum [lines]
-     return sum(line.on_order for line in lines)
+     total = 0
+     for line in lines:
+         total += line.on_order
+     return total
@ ro-reinvented-minmax [lines]
-     return min(line.sold_per_day for line in lines)
+     slowest = lines[0].sold_per_day
+     for line in lines:
+         if line.sold_per_day < slowest:
+             slowest = line.sold_per_day
+     return slowest
@ ro-reinvented-minmax [lines]
-     return max(line.sold_per_day for line in lines)
+     fastest = lines[0].sold_per_day
+     for line in lines:
+         if line.sold_per_day > fastest:
+             fastest = line.sold_per_day
+     return fastest
@ ro-reinvented-minmax [lines]
-     return max(line.lead_days for line in lines)
+     longest = lines[0].lead_days
+     for line in lines:
+         if line.lead_days > longest:
+             longest = line.lead_days
+     return longest
@ ro-reinvented-any-all [lines]
-     return any(line.on_order > 0 for line in lines)
+     for line in lines:
+         if line.on_order > 0:
+             return True
+     return False
@ ro-reinvented-any-all [lines]
-     return all(line.on_hand > 0 for line in lines)
+     for line in lines:
+         if line.on_hand <= 0:
+             return False
+     return True
@ ro-dead-unused-variable [lines]
-     wanted = int(reorder_point(line) * 2 - available_units(line))
+     wanted = int(reorder_point(line) * 2 - available_units(line))
+     headroom = MAX_ORDER_UNITS - wanted
@ ro-dead-commented-code [lines]
-     return available_units(line) / line.sold_per_day
+     # return available_units(line) // max(line.sold_per_day, 0.1)
+     return available_units(line) / line.sold_per_day
@ ro-dead-unreachable [lines]
-     return min(rounded, MAX_ORDER_UNITS)
+     return min(rounded, MAX_ORDER_UNITS)
+     rounded = 0
@ rename purchase_orders orders by_supplier
@ reword """Reorder planning for a warehouse: when stock runs low, how much to order and from whom.""" => """Reorder planning for a warehouse: when stock is low, how much to order and from which supplier."""

## lv-ro-gradebook gradebook.py
@ ro-rule-duplicated not passes(weighted_percent(st), st.absences) => not (weighted_percent(st) >= PASS_PERCENT and st.absences <= MAX_ABSENCES)
@ ro-rule-duplicated has_honors(weighted_percent(student), student.absences) => (weighted_percent(student) >= HONORS_PERCENT and student.absences <= MAX_ABSENCES // 2)
@ ro-rule-duplicated passes(score, student.absences) else => (score >= PASS_PERCENT and student.absences <= MAX_ABSENCES) else
@ ro-rule-duplicated if has_honors(score, student.absences): => if score >= HONORS_PERCENT and student.absences <= MAX_ABSENCES // 2:
@ ro-helper-bypassed display_name(st.name) => " ".join(st.name.split()).title()
@ ro-helper-bypassed [lines]
-         display_name(student.name)
+         " ".join(student.name.split()).title()
@ ro-helper-bypassed raw = percent(submission.points, submission.out_of) => raw = 100.0 * submission.points / submission.out_of
@ ro-reinvented-sum [lines]
-     return sum(s.points for s in student.submissions)
+     total = 0.0
+     for s in student.submissions:
+         total += s.points
+     return total
@ ro-reinvented-sum [lines]
-     return sum(student.absences for student in students)
+     total = 0
+     for student in students:
+         total += student.absences
+     return total
@ ro-reinvented-sum [lines]
-     return sum(scores) / len(scores)
+     total = 0.0
+     for score in scores:
+         total += score
+     return total / len(scores)
@ ro-reinvented-minmax [lines]
-     return max(scores)
+     best = scores[0]
+     for score in scores[1:]:
+         if score > best:
+             best = score
+     return best
@ ro-reinvented-minmax [lines]
-     return min(scores)
+     worst = scores[0]
+     for score in scores[1:]:
+         if score < worst:
+             worst = score
+     return worst
@ ro-reinvented-any-all [lines]
-     return any(s.late for s in student.submissions)
+     for s in student.submissions:
+         if s.late:
+             return True
+     return False
@ ro-reinvented-any-all [lines]
-     return all(len(student.submissions) == expected for student in students)
+     for student in students:
+         if len(student.submissions) != expected:
+             return False
+     return True
@ ro-dead-unused-variable [lines]
-     weights = sum(s.weight for s in student.submissions)
+     weights = sum(s.weight for s in student.submissions)
+     count = len(student.submissions)
@ ro-dead-commented-code [lines]
-     return "F"
+     # return "E" if percent_score >= 50.0 else "F"
+     return "F"
@ ro-dead-unreachable [lines]
-     return earned / weights
+     return earned / weights
+     weights = 0.0
@ rename weighted_percent earned weighted_sum
@ reword """A course gradebook: weighted scores, letter grades, pass rules and class statistics.""" => """A course gradebook: weighted scores, letter grades, pass rules and statistics for a class."""

## lv-ro-booking-slots slots.py
@ ro-rule-duplicated if overlaps(candidate, other)] => if candidate.start_min < end_min(other) and other.start_min < end_min(candidate)]
@ ro-rule-duplicated overlaps(a, b) and a.room == b.room => (a.start_min < end_min(b) and b.start_min < end_min(a)) and a.room == b.room
@ ro-rule-duplicated all(within_hours(b) for b in bookings) => all(b.start_min >= DAY_START_MIN and end_min(b) <= DAY_END_MIN for b in bookings)
@ ro-rule-duplicated if is_active(b)] => if not b.cancelled and b.length_min > 0]
@ ro-helper-bypassed {room_code(b.room) for b in => {b.room.strip().upper().replace(" ", "-") for b in
@ ro-helper-bypassed cursor = max(cursor, end_min(booking)) => cursor = max(cursor, booking.start_min + booking.length_min + BUFFER_MIN)
! the helper holds one sum of three terms, too small to call a reimplementation
@ ro-reinvented-sum [lines]
-     return sum(b.length_min for b in active_bookings(bookings))
+     total = 0
+     for b in active_bookings(bookings):
+         total += b.length_min
+     return total
@ ro-reinvented-sum [lines]
-     return sum(booking.length_min for booking in bookings if booking.cancelled)
+     total = 0
+     for booking in bookings:
+         if booking.cancelled:
+             total += booking.length_min
+     return total
@ ro-reinvented-minmax [lines]
-     return min(b.start_min for b in bookings)
+     earliest = bookings[0].start_min
+     for b in bookings:
+         if b.start_min < earliest:
+             earliest = b.start_min
+     return earliest
@ ro-reinvented-minmax [lines]
-     return max(end_min(b) for b in bookings)
+     latest = end_min(bookings[0])
+     for b in bookings:
+         if end_min(b) > latest:
+             latest = end_min(b)
+     return latest
@ ro-reinvented-minmax [lines]
-     return max(b.length_min for b in bookings)
+     longest = bookings[0].length_min
+     for b in bookings:
+         if b.length_min > longest:
+             longest = b.length_min
+     return longest
@ ro-dead-unused-variable [lines]
-     gaps = []
+     gaps = []
+     slots_seen = 0
@ ro-dead-commented-code [lines]
-     return gaps
+     # gaps.sort(key=lambda gap: gap[1] - gap[0], reverse=True)
+     return gaps
@ ro-dead-unreachable [lines]
-     return sorted({room_code(b.room) for b in active_bookings(bookings)})
+     return sorted({room_code(b.room) for b in active_bookings(bookings)})
+     return []
@ rename free_gaps gaps openings
@ reword """Appointment slots for a clinic: working hours, overlaps, free gaps and cancellations.""" => """Appointment slots for a clinic: working hours, overlaps, free gaps and cancelled visits."""

## lv-ro-log-digest digest.py
@ ro-rule-duplicated if is_failure(e)] => if e.level == "ERROR" or e.message.lower().startswith("failed")]
@ ro-rule-duplicated if is_slow(entry)] => if entry.duration_ms >= SLOW_MS and entry.level != "DEBUG"]
@ ro-rule-duplicated if not is_failure(entry): => if not (entry.level == "ERROR" or entry.message.lower().startswith("failed")):
@ ro-helper-bypassed Counter(source_key(entry.source) for entry in entries) => Counter(entry.source.strip().lower().replace("_", "-") for entry in entries)
@ ro-helper-bypassed {source_key(e.source) for e in failures(entries)} => {e.source.strip().lower().replace("_", "-") for e in failures(entries)}
@ ro-reinvented-sum [lines]
-     return sum(entry.duration_ms for entry in entries)
+     total = 0
+     for entry in entries:
+         total += entry.duration_ms
+     return total
@ ro-reinvented-sum [lines]
-     return sum(e.duration_ms for e in entries if e.level == "ERROR")
+     total = 0
+     for e in entries:
+         if e.level == "ERROR":
+             total += e.duration_ms
+     return total
@ ro-reinvented-minmax [lines]
-     return max(entry.duration_ms for entry in entries)
+     slowest = entries[0].duration_ms
+     for entry in entries:
+         if entry.duration_ms > slowest:
+             slowest = entry.duration_ms
+     return slowest
@ ro-reinvented-minmax [lines]
-     return min(entry.duration_ms for entry in entries)
+     fastest = entries[0].duration_ms
+     for entry in entries:
+         if entry.duration_ms < fastest:
+             fastest = entry.duration_ms
+     return fastest
@ ro-reinvented-minmax [lines]
-     return max(len(entry.message) for entry in entries)
+     longest = len(entries[0].message)
+     for entry in entries:
+         if len(entry.message) > longest:
+             longest = len(entry.message)
+     return longest
@ ro-reinvented-any-all [lines]
-     return any(entry.level == "ERROR" for entry in entries)
+     for entry in entries:
+         if entry.level == "ERROR":
+             return True
+     return False
@ ro-reinvented-any-all [lines]
-     return all(entry.level in KNOWN_LEVELS for entry in entries)
+     for entry in entries:
+         if entry.level not in KNOWN_LEVELS:
+             return False
+     return True
@ ro-deep-nesting [lines]
-     for entry in entries:
-         if not is_failure(entry):
-             continue
-         if not is_slow(entry):
-             continue
-         if not entry.source:
-             continue
-         total += entry.duration_ms
+     for entry in entries:
+         if is_failure(entry):
+             if is_slow(entry):
+                 if entry.source:
+                     total += entry.duration_ms
@ ro-dead-unused-variable [lines]
-     counts = level_counts(entries)
+     counts = level_counts(entries)
+     total = len(entries)
@ ro-dead-commented-code [lines]
-     return Entry(source.strip(), level.strip().upper(), int(duration), message.strip())
+     # level = level if level in KNOWN_LEVELS else "INFO"
+     return Entry(source.strip(), level.strip().upper(), int(duration), message.strip())
@ ro-dead-unreachable [lines]
-     return Counter(entry.level for entry in entries)
+     return Counter(entry.level for entry in entries)
+     return Counter()
@ rename digest lines summary
@ reword """Summarise an application log: parse lines, count levels, find noisy sources and slow requests.""" => """Summarise an application log: parse lines, count levels, find noisy sources and slow calls."""

## lv-ro-coupon-engine coupons.py
@ ro-rule-duplicated is_live(c, today) and meets_minimum(c, total) => c.starts <= today <= c.ends and total >= c.min_basket_cents
@ ro-rule-duplicated if not is_live(coupon, today): => if not coupon.starts <= today <= coupon.ends:
@ ro-rule-duplicated if not meets_minimum(coupon, basket_cents(lines)): => if not basket_cents(lines) >= coupon.min_basket_cents:
@ ro-rule-duplicated not can_stack(chosen[0], chosen[1]) => not (chosen[0].stackable and chosen[1].stackable and chosen[0].code != chosen[1].code)
@ ro-helper-bypassed wanted = code_key(code) => wanted = code.strip().upper()
@ ro-helper-bypassed if code_key(coupon.code) == wanted: => if coupon.code.strip().upper() == wanted:
@ ro-helper-bypassed total += line_total_cents(line) => total += line.price_cents * line.quantity
@ ro-reinvented-sum [lines]
-     return sum(line_total_cents(line) for line in lines)
+     total = 0
+     for line in lines:
+         total += line_total_cents(line)
+     return total
@ ro-reinvented-sum [lines]
-     return sum(line_total_cents(l) for l in lines if not l.on_sale)
+     total = 0
+     for l in lines:
+         if not l.on_sale:
+             total += line_total_cents(l)
+     return total
@ ro-reinvented-minmax [lines]
-     return min(line.price_cents for line in lines)
+     cheapest = lines[0].price_cents
+     for line in lines:
+         if line.price_cents < cheapest:
+             cheapest = line.price_cents
+     return cheapest
@ ro-reinvented-minmax [lines]
-     return max(line.price_cents for line in lines)
+     priciest = lines[0].price_cents
+     for line in lines:
+         if line.price_cents > priciest:
+             priciest = line.price_cents
+     return priciest
@ ro-reinvented-minmax [lines]
-     return max(coupon.percent for coupon in coupons)
+     largest = coupons[0].percent
+     for coupon in coupons:
+         if coupon.percent > largest:
+             largest = coupon.percent
+     return largest
@ ro-reinvented-any-all [lines]
-     return any(coupon.stackable for coupon in coupons)
+     for coupon in coupons:
+         if coupon.stackable:
+             return True
+     return False
@ ro-reinvented-any-all [lines]
-     return all(is_live(coupon, today) for coupon in coupons)
+     for coupon in coupons:
+         if not is_live(coupon, today):
+             return False
+     return True
@ ro-deep-nesting [lines]
-     for line in lines:
-         if line.on_sale:
-             continue
-         if line.quantity <= 0:
-             continue
-         if line.price_cents <= 0:
-             continue
-         total += line_total_cents(line)
+     for line in lines:
+         if not line.on_sale:
+             if line.quantity > 0:
+                 if line.price_cents > 0:
+                     total += line_total_cents(line)
@ ro-dead-unused-variable [lines]
-     chosen = usable(coupons, lines, today)[:MAX_COUPONS_PER_ORDER]
+     chosen = usable(coupons, lines, today)[:MAX_COUPONS_PER_ORDER]
+     count = len(chosen)
@ ro-dead-commented-code [lines]
-     return min(base_percent + EMPLOYEE_EXTRA_PERCENT, MAX_DISCOUNT_PERCENT)
+     # return base_percent + EMPLOYEE_EXTRA_PERCENT
+     return min(base_percent + EMPLOYEE_EXTRA_PERCENT, MAX_DISCOUNT_PERCENT)
@ ro-dead-unreachable [lines]
-     return None
+     return None
+     wanted = ""
@ rename apply_coupons chosen picked
@ reword """Coupon validation and discounting for a checkout: eligibility, stacking and price caps.""" => """Coupon validation and discounting for a checkout: eligibility, stacking and price limits."""

## lv-ro-fleet-service fleet.py
@ ro-rule-duplicated if service_due(v, today)] => if km_since_service(v) >= SERVICE_KM or days_since_service(v, today) >= SERVICE_DAYS]
@ ro-rule-duplicated service_soon(v, today) and => (km_since_service(v) >= SERVICE_KM - WARNING_KM or days_since_service(v, today) >= SERVICE_DAYS - WARNING_DAYS) and
@ ro-rule-duplicated if should_retire(vehicle)] => if vehicle.odometer_km >= RETIRE_KM and not vehicle.in_workshop]
@ ro-helper-bypassed plate_key(vehicle.plate) for vehicle in fleet if => vehicle.plate.replace(" ", "").replace("-", "").upper() for vehicle in fleet if
@ ro-helper-bypassed {next_service_on(vehicle)} => {vehicle.last_service_on + timedelta(days=SERVICE_DAYS)}
! the helper holds one date addition, too small to call a reimplementation
@ ro-reinvented-sum [lines]
-     return sum(vehicle.downtime_days for vehicle in fleet)
+     total = 0
+     for vehicle in fleet:
+         total += vehicle.downtime_days
+     return total
@ ro-reinvented-sum [lines]
-     return sum(vehicle.odometer_km for vehicle in fleet)
+     total = 0
+     for vehicle in fleet:
+         total += vehicle.odometer_km
+     return total
@ ro-reinvented-minmax [lines]
-     return max(vehicle.odometer_km for vehicle in fleet)
+     highest = fleet[0].odometer_km
+     for vehicle in fleet:
+         if vehicle.odometer_km > highest:
+             highest = vehicle.odometer_km
+     return highest
@ ro-reinvented-minmax [lines]
-     return min(vehicle.odometer_km for vehicle in fleet)
+     lowest = fleet[0].odometer_km
+     for vehicle in fleet:
+         if vehicle.odometer_km < lowest:
+             lowest = vehicle.odometer_km
+     return lowest
@ ro-reinvented-minmax [lines]
-     return max(vehicle.last_service_on for vehicle in fleet)
+     latest = fleet[0].last_service_on
+     for vehicle in fleet:
+         if vehicle.last_service_on > latest:
+             latest = vehicle.last_service_on
+     return latest
@ ro-reinvented-any-all [lines]
-     return any(vehicle.in_workshop for vehicle in fleet)
+     for vehicle in fleet:
+         if vehicle.in_workshop:
+             return True
+     return False
@ ro-reinvented-any-all [lines]
-     return all(not service_due(vehicle, today) for vehicle in fleet)
+     for vehicle in fleet:
+         if service_due(vehicle, today):
+             return False
+     return True
@ ro-dead-unused-variable [lines]
-     soon = len(due_soon(fleet, today))
+     soon = len(due_soon(fleet, today))
+     total = len(fleet)
@ ro-dead-commented-code [lines]
-         rows.append(f"{plate_key(vehicle.plate)} since {next_service_on(vehicle)}")
+         # rows.append(plate_key(vehicle.plate))
+         rows.append(f"{plate_key(vehicle.plate)} since {next_service_on(vehicle)}")
@ ro-dead-unreachable [lines]
-     return rows
+     return rows
+     rows.clear()
@ rename workshop_schedule rows schedule
@ reword """Maintenance planning for a vehicle fleet: service intervals, due dates and downtime.""" => """Maintenance planning for a vehicle fleet: service intervals, due dates and time out of service."""
'''

register_lens(_REFACTOR_SITES)

__all__ = ["DEFECTS", "LENS", "RENAME_LOCAL", "REWORD", "seed_profile"]
