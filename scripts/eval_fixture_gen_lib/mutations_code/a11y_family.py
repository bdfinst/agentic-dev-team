"""Code-defect mutations and seed profiles for a11y-review.

Each `Defect` names one defect class the a11y-review contract lists under
`## Detect`. A seed's site table (the syntax of `surface.parse_sites`) lists, per
defect, the places in a clean HTML seed where it can be planted: the exact text
to replace and what replaces it. Each site becomes one `Target`, and
`ExactReplace` refuses any mutant that differs from its seed in more than one
hunk, so the planted defect is the only difference a lens is graded on.

A defect is planted only where the markup alone shows it: a missing attribute, a
non-semantic element, a computed contrast ratio under 4.5:1, a dropped
announcement or focus call. A judgment call such as a poor alt text is not
planted. A site whose text no longer occurs exactly once in its seed is blocked,
so a drifted seed fails loudly instead of planting a wrong label.

Two behavior-preserving kinds, a reworded `<title>` and a reworded sentence of
visible copy, give clean derivatives of the same seeds.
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
    finding_ids,
    make_target,
    require_fixtures_dir,
)
from ._sites import line_of
from .surface import Defect, SeedSpec, TableSite, _changed_line, parse_sites

A11Y = "a11y-review"
REWORD_TITLE = "a11y-reword-title"
REWORD_COPY = "a11y-reword-copy"
CLEAN_KINDS = (REWORD_TITLE, REWORD_COPY)

_ERROR_OR_WARNING = ("error", "warning")
_WARNING_OR_SUGGESTION = ("warning", "suggestion")


def _defect(name, summary, keywords, section="Detect", severities=_ERROR_OR_WARNING):
    return Defect(name, A11Y, summary, keywords, severities, section)


DEFECTS = (
    _defect(
        "a11y-img-alt-drop",
        "image with no alt attribute",
        "alt|alternative text|text alternative|accessible name|missing alt",
    ),
    _defect(
        "a11y-input-label-drop",
        "form control whose label element was replaced by plain text",
        "label|accessible name|unlabeled|unlabelled|not associated|aria-label",
    ),
    _defect(
        "a11y-name-drop",
        "icon-only button with no accessible name",
        "accessible name|aria-label|no name|unnamed|discernible|screen reader|icon-only|icon only|no text",
    ),
    _defect(
        "a11y-svg-name-drop",
        "SVG icon that carries information but has no accessible text",
        "svg|accessible text|aria-label|accessible name|text alternative|title",
    ),
    _defect(
        "a11y-div-button",
        "button replaced by a clickable div",
        "div|button|keyboard|focus|semantic|tabindex|clickable|interactive|operable",
    ),
    _defect(
        "a11y-semantic-div",
        "landmark element replaced by a div",
        "semantic|landmark|div|nav|aside|footer|element|role",
    ),
    _defect(
        "a11y-heading-skip",
        "heading level skipped",
        "heading|skip|level|hierarchy|h2|h3|h4|h5|outline",
    ),
    _defect(
        "a11y-role-redundant",
        "role added that the element already has",
        "redundant|implicit|unnecessary|already|duplicate",
        severities=_WARNING_OR_SUGGESTION,
    ),
    _defect(
        "a11y-aria-hidden-focusable",
        "aria-hidden on a focusable element",
        "aria-hidden|hidden|focusable|keyboard|screen reader|assistive",
    ),
    _defect(
        "a11y-live-drop",
        "live region attributes removed from a status region",
        "aria-live|live region|announce|status|alert|screen reader|dynamic",
    ),
    _defect(
        "a11y-announce-drop",
        "update to a live region no longer made",
        "announce|aria-live|live region|screen reader|not announced|status|update|dynamic|route",
    ),
    _defect(
        "a11y-focus-insert-drop",
        "focus no longer moved to content inserted on screen",
        "focus|focus management|moved|dynamic|screen reader|keyboard|inserted",
    ),
    _defect(
        "a11y-contrast-low",
        "text color changed to one below the 4.5:1 contrast ratio",
        "contrast|ratio|4.5|wcag|color|colour|legib",
    ),
    _defect(
        "a11y-outline-none",
        "focus outline removed with no replacement",
        "focus|outline|indicator|visible|focus-visible|keyboard",
    ),
    _defect(
        "a11y-required-drop",
        "required attributes removed from a field the label calls required",
        "required|aria-required|mandatory|indicat|programmatic",
    ),
    _defect(
        "a11y-error-unassociated",
        "error message no longer associated with its field",
        "aria-describedby|describedby|error|associat|linked|programmatic|announced",
    ),
    _defect(
        "a11y-tabindex-drop",
        "custom widget with no tabindex",
        "tabindex|focus|keyboard|focusable|tab order|reachable",
    ),
    _defect(
        "a11y-keyhandler-drop",
        "custom widget with a click handler but no key handler",
        "keyboard|keydown|key handler|enter|space|onkeydown|operable|key",
    ),
    _defect(
        "a11y-modal-nontrapping",
        "modal dialog opened non-modally, so focus is not trapped",
        "focus|trap|modal|showmodal|dialog|inert|background",
    ),
    _defect(
        "a11y-focus-not-returned",
        "focus no longer returned to the control that opened a dialog",
        "focus|return|restore|opener|trigger|dialog|close",
    ),
    _defect(
        "a11y-trap-no-escape",
        "focus trap with no Escape key to leave it",
        "escape|esc|trap|keyboard|dismiss|close|exit",
    ),
)
DEFECT_BY_NAME = {defect.name: defect for defect in DEFECTS}


def defect_targets(
    defect: Defect, path: str, text: str, sites: list[TableSite]
) -> tuple[Target, ...]:
    """One target per site: the finding id names the file and the line of the site."""
    lines = [_changed_line(text, site) for site in sites]
    ids = finding_ids(defect.name, path, lines)
    targets = []
    for site, line, finding_id in zip(sites, lines, ids, strict=True):
        found = text.count(site.old)
        reason = site.blocked or (
            None
            if found == 1
            else f"{path} has {found} occurrences of the site text, not one"
        )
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
    targets = {}
    for kind, sites in spec.sites.items():
        if kind in CLEAN_KINDS:
            (site,) = sites
            targets[kind] = (
                Target(
                    f"wording of {spec.code} line {line_of(text, site.old)} changed, meaning kept",
                    edits=(ExactReplace(spec.code, site.old, site.new),),
                ),
            )
        else:
            targets[kind] = defect_targets(DEFECT_BY_NAME[kind], spec.code, text, sites)
    return SeedProfile(
        stem=spec.stem, agent=A11Y, targets=targets, verdicts=(None, None)
    )


def register_a11y(table: str) -> None:
    for defect in DEFECTS:
        register_mutation(MutationKind(defect.name, "site"))
    for kind in CLEAN_KINDS:
        register_mutation(MutationKind(kind, "derivative", indexed=False))
    for spec in parse_sites(table):
        if (profile := seed_profile(spec)) is not None:
            register_seed(profile)


_A11Y_SITES = r"""
## lv-a11y-signup-form signup.html
@ a11y-input-label-drop <label for="username">Username (required)</label> => <span>Username (required)</span>
@ a11y-input-label-drop <label for="email">Email address (required)</label> => <span>Email address (required)</span>
@ a11y-input-label-drop <label for="password">Password (required)</label> => <span>Password (required)</span>
@ a11y-input-label-drop <label for="country">Country</label> => <span>Country</span>
@ a11y-input-label-drop <label for="terms">I accept the terms of service</label> => <span>I accept the terms of service</span>
@ a11y-required-drop required aria-required="true" aria-describedby="usernameHint" => aria-describedby="usernameHint"
@ a11y-required-drop required aria-required="true" aria-invalid="true" aria-describedby="emailError" => aria-invalid="true" aria-describedby="emailError"
@ a11y-required-drop required aria-required="true" aria-invalid="true" aria-describedby="passwordError" => aria-invalid="true" aria-describedby="passwordError"
@ a11y-error-unassociated aria-invalid="true" aria-describedby="emailError" /> => aria-invalid="true" />
@ a11y-error-unassociated aria-invalid="true" aria-describedby="passwordError" /> => aria-invalid="true" />
@ a11y-live-drop <div id="formStatus" role="status" aria-live="polite"></div> => <div id="formStatus"></div>
@ a11y-contrast-low .hint { color: #595959; } => .hint { color: #b0b0b0; }
@ a11y-contrast-low .error { color: #a30000; } => .error { color: #ff9a9a; }
@ a11y-outline-none :focus-visible { outline: 3px solid #005fcc; outline-offset: 2px; } => :focus-visible { outline: none; }
@ a11y-reword-title <title>Create your account</title> => <title>Sign up for an account</title>
@ a11y-reword-copy <span id="usernameHint" class="hint">Letters and digits only.</span> => <span id="usernameHint" class="hint">Use letters and digits only.</span>

## lv-a11y-product-gallery gallery.html
@ a11y-img-alt-drop src="mug.jpg" alt="Blue ceramic mug with a wide handle" => src="mug.jpg"
@ a11y-img-alt-drop src="bowl.jpg" alt="Shallow speckled serving bowl" => src="bowl.jpg"
@ a11y-img-alt-drop src="vase.jpg" alt="Tall white vase with a narrow neck" => src="vase.jpg"
@ a11y-img-alt-drop src="plate.jpg" alt="Set of four matte green dinner plates" => src="plate.jpg"
@ a11y-svg-name-drop <svg role="img" aria-label="Free shipping" width="16" => <svg role="img" width="16"
@ a11y-svg-name-drop <svg role="img" aria-label="Fragile item" width="16" => <svg role="img" width="16"
@ a11y-name-drop <button type="button" class="icon-btn" aria-label="Remove Harbor mug from basket"> => <button type="button" class="icon-btn">
@ a11y-name-drop <button type="button" class="icon-btn" aria-label="Remove Dune bowl from basket"> => <button type="button" class="icon-btn">
@ a11y-heading-skip <h3>Washing</h3> => <h5>Washing</h5>
@ a11y-semantic-div <nav aria-label="Primary"><a href="/shop">Shop</a> <a href="/about">About</a> <a href="/contact">Contact</a></nav> => <div class="primary-links"><a href="/shop">Shop</a> <a href="/about">About</a> <a href="/contact">Contact</a></div>
@ a11y-semantic-div <footer><p>Studio Ceramics, 12 Kiln Road</p></footer> => <div class="page-footer"><p>Studio Ceramics, 12 Kiln Road</p></div>
@ a11y-reword-title <title>Studio Ceramics</title> => <title>Studio Ceramics shop</title>
@ a11y-reword-copy <p>Hand wash with a soft sponge and mild soap.</p> => <p>Wash by hand with a soft sponge and mild soap.</p>

## lv-a11y-settings-switches settings.html
@ a11y-tabindex-drop aria-labelledby="digestLabel" tabindex="0" onclick="toggle(this)" => aria-labelledby="digestLabel" onclick="toggle(this)"
@ a11y-tabindex-drop aria-labelledby="mentionLabel" tabindex="0" onclick="toggle(this)" => aria-labelledby="mentionLabel" onclick="toggle(this)"
@ a11y-tabindex-drop aria-labelledby="billingLabel" tabindex="0" onclick="toggle(this)" => aria-labelledby="billingLabel" onclick="toggle(this)"
@ a11y-keyhandler-drop aria-labelledby="replyLabel" tabindex="0" onclick="toggle(this)" onkeydown="onSwitchKey(event, this)" => aria-labelledby="replyLabel" tabindex="0" onclick="toggle(this)"
@ a11y-keyhandler-drop aria-labelledby="remindLabel" tabindex="0" onclick="toggle(this)" onkeydown="onSwitchKey(event, this)" => aria-labelledby="remindLabel" tabindex="0" onclick="toggle(this)"
@ a11y-keyhandler-drop aria-labelledby="newsLabel" tabindex="0" onclick="toggle(this)" onkeydown="onSwitchKey(event, this)" => aria-labelledby="newsLabel" tabindex="0" onclick="toggle(this)"
@ a11y-div-button <button type="button" id="resetBtn" onclick="resetAll()">Reset to defaults</button> => <div id="resetBtn" class="btn" onclick="resetAll()">Reset to defaults</div>
@ a11y-div-button <button type="button" id="testBtn" onclick="sendTest()">Send a test notification</button> => <div id="testBtn" class="btn" onclick="sendTest()">Send a test notification</div>
@ a11y-role-redundant <button type="button" id="resetBtn" onclick="resetAll()"> => <button type="button" role="button" id="resetBtn" onclick="resetAll()">
@ a11y-aria-hidden-focusable <a href="/help/notifications" class="help-link">Help</a> => <a href="/help/notifications" class="help-link" aria-hidden="true">Help</a>
@ a11y-aria-hidden-focusable <a href="/settings/export" class="export-link">Export settings</a> => <a href="/settings/export" class="export-link" aria-hidden="true">Export settings</a>
@ a11y-live-drop <div id="saveStatus" role="status" aria-live="polite"></div> => <div id="saveStatus"></div>
@ a11y-outline-none :focus-visible { outline: 3px solid #005fcc; outline-offset: 2px; } => :focus-visible { outline: none; }
@ a11y-reword-title <title>Notification settings</title> => <title>Your notification settings</title>
@ a11y-reword-copy <span id="newsLabel">Product news</span> => <span id="newsLabel">News about the product</span>

## lv-a11y-dashboard-report dashboard.html
@ a11y-heading-skip <h3>By region</h3> => <h5>By region</h5>
@ a11y-heading-skip <h3>Reasons</h3> => <h5>Reasons</h5>
@ a11y-semantic-div <nav aria-label="Breadcrumb"><a href="/">Home</a> / <a href="/reports">Reports</a> / Q3</nav> => <div class="crumbs"><a href="/">Home</a> / <a href="/reports">Reports</a> / Q3</div>
@ a11y-semantic-div <aside aria-label="Reading tip"><p>Open the table view for exact values.</p></aside> => <div class="tip"><p>Open the table view for exact values.</p></div>
@ a11y-semantic-div <footer><p class="muted">Prepared by the analytics team.</p></footer> => <div class="page-footer"><p class="muted">Prepared by the analytics team.</p></div>
@ a11y-contrast-low .muted { color: #595959; } => .muted { color: #b5b5b5; }
@ a11y-contrast-low .caption { color: #4a4a4a; } => .caption { color: #a8a8a8; }
@ a11y-contrast-low .delta-down { color: #a30000; } => .delta-down { color: #ff8f8f; }
@ a11y-name-drop <button type="button" id="refreshBtn" aria-label="Refresh figures"> => <button type="button" id="refreshBtn">
@ a11y-live-drop <p id="refreshNote" class="muted" role="status" aria-live="polite"> => <p id="refreshNote" class="muted">
@ a11y-img-alt-drop src="revenue-region.png" alt="Bar chart: North 4.1 million, South 3.2 million, West 2.7 million" => src="revenue-region.png"
@ a11y-outline-none :focus-visible { outline: 3px solid #005fcc; outline-offset: 2px; } => :focus-visible { outline: none; }
@ a11y-reword-title <title>Quarterly report</title> => <title>Quarterly business report</title>
@ a11y-reword-copy <p>Pro churn fell to 2.1 percent while Free churn rose to 5.4 percent.</p> => <p>Churn on Pro fell to 2.1 percent while churn on Free rose to 5.4 percent.</p>

## lv-a11y-confirm-dialog dialog.html
@ a11y-modal-nontrapping renameBtn.addEventListener("click", () => renameDialog.showModal()); => renameBtn.addEventListener("click", () => renameDialog.show());
@ a11y-modal-nontrapping deleteBtn.addEventListener("click", () => deleteDialog.showModal()); => deleteBtn.addEventListener("click", () => deleteDialog.show());
@ a11y-focus-not-returned [lines]
-       renameDialog.addEventListener("close", () => renameBtn.focus());
@ a11y-focus-not-returned [lines]
-       deleteDialog.addEventListener("close", () => deleteBtn.focus());
@ a11y-trap-no-escape [lines]
-         if (event.key === "Escape") {
-           closeMenu();
-           return;
-         }
@ a11y-input-label-drop <label for="newName">New name</label> => <span>New name</span>
@ a11y-name-drop <button type="button" id="helpBtn" aria-label="Open settings help"> => <button type="button" id="helpBtn">
@ a11y-div-button <button type="button" id="deleteBtn">Delete project</button> => <div id="deleteBtn" class="btn">Delete project</div>
@ a11y-div-button <button type="button" id="renameBtn">Rename project</button> => <div id="renameBtn" class="btn">Rename project</div>
@ a11y-aria-hidden-focusable <a href="/docs/projects" class="docs-link">Project docs</a> => <a href="/docs/projects" class="docs-link" aria-hidden="true">Project docs</a>
@ a11y-role-redundant id="menuBtn" aria-haspopup="true" => id="menuBtn" role="button" aria-haspopup="true"
@ a11y-reword-title <title>Project settings</title> => <title>Settings for this project</title>
@ a11y-reword-copy <p>This cannot be undone.</p> => <p>This action cannot be undone.</p>

## lv-a11y-spa-router app.html
@ a11y-announce-drop [lines]
-         document.getElementById("announcer").textContent = `${titles[route]} loaded`;
@ a11y-announce-drop [lines]
-         document.getElementById("resultCount").textContent = `${hits.length} messages match`;
@ a11y-announce-drop [lines]
-         document.getElementById("toast").textContent = "Draft saved";
! the line is the only feedback the save gives, so removing it leaves no update to announce and plants a missing-feedback change, not an announcement defect
@ a11y-focus-insert-drop [lines]
-         document.getElementById("detailTitle").focus();
@ a11y-focus-insert-drop [lines]
-         document.getElementById("composeTitle").focus();
@ a11y-live-drop <div id="announcer" class="sr-only" role="status" aria-live="polite"></div> => <div id="announcer" class="sr-only"></div>
@ a11y-live-drop <div id="toast" class="meta" role="status" aria-live="polite"></div> => <div id="toast" class="meta"></div>
@ a11y-live-drop <p id="resultCount" class="meta" aria-live="polite"></p> => <p id="resultCount" class="meta"></p>
@ a11y-input-label-drop <label for="filterBox">Filter messages</label> => <span>Filter messages</span>
@ a11y-img-alt-drop src="avatar.png" alt="Signed in as Priya Raman" => src="avatar.png"
@ a11y-name-drop <button type="button" id="composeBtn" aria-label="Write a new message"> => <button type="button" id="composeBtn">
@ a11y-contrast-low .meta { color: #595959; } => .meta { color: #b0b0b0; }
@ a11y-semantic-div <nav aria-label="Main"><a href="#/inbox">Inbox</a> <a href="#/sent">Sent</a> <a href="#/drafts">Drafts</a></nav> => <div class="main-links"><a href="#/inbox">Inbox</a> <a href="#/sent">Sent</a> <a href="#/drafts">Drafts</a></div>
@ a11y-outline-none :focus-visible { outline: 3px solid #005fcc; outline-offset: 2px; } => :focus-visible { outline: none; }
@ a11y-reword-title <title>Mail</title> => <title>Mail inbox</title>
@ a11y-reword-copy <h2 id="composeTitle" tabindex="-1">New message</h2> => <h2 id="composeTitle" tabindex="-1">Write a message</h2>

## lv-a11y-checkout-payment checkout.html
@ a11y-input-label-drop <label for="cardNumber">Card number (required)</label> => <span>Card number (required)</span>
@ a11y-input-label-drop <label for="cardExpiry">Expiry date (required)</label> => <span>Expiry date (required)</span>
@ a11y-input-label-drop <label for="cardCvc">Security code (required)</label> => <span>Security code (required)</span>
@ a11y-input-label-drop <label for="postcode">Billing postcode</label> => <span>Billing postcode</span>
@ a11y-required-drop autocomplete="cc-name" required aria-required="true" /> => autocomplete="cc-name" />
@ a11y-required-drop autocomplete="cc-csc" required aria-required="true" /> => autocomplete="cc-csc" />
@ a11y-required-drop autocomplete="cc-number" required aria-required="true" aria-invalid="true" => autocomplete="cc-number" aria-invalid="true"
@ a11y-error-unassociated aria-invalid="true" aria-describedby="cardNumberError" /> => aria-invalid="true" />
@ a11y-error-unassociated aria-invalid="true" aria-describedby="cardExpiryError" /> => aria-invalid="true" />
@ a11y-live-drop <div id="paymentStatus" role="alert"></div> => <div id="paymentStatus"></div>
@ a11y-contrast-low .secure-note { color: #4d4d4d; } => .secure-note { color: #aaaaaa; }
@ a11y-contrast-low .field-error { color: #9b1c1c; } => .field-error { color: #ee9090; }
@ a11y-outline-none :focus-visible { outline: 3px solid #005fcc; outline-offset: 2px; } => :focus-visible { outline: none; }
@ a11y-reword-title <title>Payment</title> => <title>Pay for your order</title>
@ a11y-reword-copy <p class="secure-note">Card details are sent over an encrypted connection.</p> => <p class="secure-note">Card details travel over an encrypted connection.</p>

## lv-a11y-article-blog article.html
@ a11y-heading-skip <h3>Watering</h3> => <h5>Watering</h5>
@ a11y-heading-skip <h3>Feeding</h3> => <h5>Feeding</h5>
@ a11y-img-alt-drop src="pots.jpg" alt="Three terracotta pots lined up along a sunny balcony rail" => src="pots.jpg"
@ a11y-img-alt-drop src="can.jpg" alt="Hand pouring water from a green watering can at the base of a plant" => src="can.jpg"
@ a11y-img-alt-drop src="harvest.jpg" alt="Wooden bowl heaped with red cherry tomatoes" => src="harvest.jpg"
@ a11y-svg-name-drop <a href="/guides/herbs"><svg aria-hidden="true" focusable="false" => <a href="/guides/herbs"><svg focusable="false"
@ a11y-svg-name-drop <a href="/guides/compost"><svg aria-hidden="true" focusable="false" => <a href="/guides/compost"><svg focusable="false"
@ a11y-semantic-div <nav aria-label="Related guides"><a href="/guides/peppers">Peppers</a> <a href="/guides/basil">Basil</a></nav> => <div class="related"><a href="/guides/peppers">Peppers</a> <a href="/guides/basil">Basil</a></div>
@ a11y-semantic-div <aside aria-label="About the author"><p>Dana grows food on a third-floor balcony.</p></aside> => <div class="author-box"><p>Dana grows food on a third-floor balcony.</p></div>
@ a11y-contrast-low .byline { color: #595959; } => .byline { color: #b0b0b0; }
@ a11y-contrast-low .photo-credit { color: #4a4a4a; } => .photo-credit { color: #a8a8a8; }
@ a11y-role-redundant <button type="button" id="shareBtn"> => <button type="button" role="button" id="shareBtn">
@ a11y-reword-title <title>Growing tomatoes on a balcony</title> => <title>How to grow tomatoes on a balcony</title>
@ a11y-reword-copy <p>A tomato plant needs at least 20 liters of soil to stay healthy.</p> => <p>To stay healthy, a tomato plant needs at least 20 liters of soil.</p>

## lv-a11y-data-filters report.html
@ a11y-input-label-drop <label for="orderQuery">Search orders</label> => <span>Search orders</span>
@ a11y-input-label-drop <label for="orderFrom">Ordered after</label> => <span>Ordered after</span>
@ a11y-name-drop <button type="button" id="exportBtn" aria-label="Export results as CSV"> => <button type="button" id="exportBtn">
@ a11y-name-drop <button type="button" class="sort-btn" aria-label="Sort by date"> => <button type="button" class="sort-btn">
@ a11y-name-drop <button type="button" class="sort-btn" aria-label="Sort by total"> => <button type="button" class="sort-btn">
@ a11y-svg-name-drop <svg role="img" aria-label="Shipped" width="14" => <svg role="img" width="14"
@ a11y-svg-name-drop <svg role="img" aria-label="Delayed" width="14" => <svg role="img" width="14"
@ a11y-contrast-low .result-count { color: #595959; } => .result-count { color: #b0b0b0; }
@ a11y-contrast-low .empty-note { color: #4d4d4d; } => .empty-note { color: #aaaaaa; }
@ a11y-div-button <button type="button" id="saveSearch" class="link-btn" onclick="saveSearch()">Save this search</button> => <div id="saveSearch" class="link-btn" onclick="saveSearch()">Save this search</div>
@ a11y-live-drop <p id="resultCount" class="result-count" role="status" aria-live="polite">3 orders found</p> => <p id="resultCount" class="result-count">3 orders found</p>
@ a11y-outline-none :focus-visible { outline: 3px solid #005fcc; outline-offset: 2px; } => :focus-visible { outline: none; }
@ a11y-reword-title <title>Order search</title> => <title>Search your orders</title>
@ a11y-reword-copy <p class="empty-note">Orders older than two years are archived.</p> => <p class="empty-note">We archive orders older than two years.</p>

## lv-a11y-tabs-accordion components.html
@ a11y-tabindex-drop aria-controls="panelBilling" tabindex="0" onclick="selectTab(this)" => aria-controls="panelBilling" onclick="selectTab(this)"
@ a11y-tabindex-drop aria-controls="panelAccount" tabindex="0" onclick="selectTab(this)" => aria-controls="panelAccount" onclick="selectTab(this)"
@ a11y-tabindex-drop aria-controls="panelPrivacy" tabindex="0" onclick="selectTab(this)" => aria-controls="panelPrivacy" onclick="selectTab(this)"
@ a11y-keyhandler-drop onclick="selectTab(this)" onkeydown="onTabKey(event, this)">Billing</div> => onclick="selectTab(this)">Billing</div>
@ a11y-keyhandler-drop onclick="selectTab(this)" onkeydown="onTabKey(event, this)">Account</div> => onclick="selectTab(this)">Account</div>
@ a11y-keyhandler-drop onclick="selectTab(this)" onkeydown="onTabKey(event, this)">Security</div> => onclick="selectTab(this)">Security</div>
@ a11y-div-button <button type="button" id="faqTrigger1" aria-expanded="false" aria-controls="faq1" onclick="toggleFaq('faq1', this)">How do I cancel?</button> => <div id="faqTrigger1" class="trigger" onclick="toggleFaq('faq1', this)">How do I cancel?</div>
@ a11y-div-button <button type="button" id="faqTrigger2" aria-expanded="false" aria-controls="faq2" onclick="toggleFaq('faq2', this)">Can I get a refund?</button> => <div id="faqTrigger2" class="trigger" onclick="toggleFaq('faq2', this)">Can I get a refund?</div>
@ a11y-name-drop <button type="button" id="closeHelp" aria-label="Close help center"> => <button type="button" id="closeHelp">
@ a11y-aria-hidden-focusable <a href="/contact" class="contact-link">Contact support</a> => <a href="/contact" class="contact-link" aria-hidden="true">Contact support</a>
@ a11y-role-redundant <button type="button" class="chip" id="chipRefund"> => <button type="button" role="button" class="chip" id="chipRefund">
@ a11y-role-redundant <button type="button" class="chip" id="chipPrivacy"> => <button type="button" role="button" class="chip" id="chipPrivacy">
@ a11y-contrast-low .answer-note { color: #595959; } => .answer-note { color: #b0b0b0; }
@ a11y-heading-skip <h2>Frequently asked questions</h2> => <h4>Frequently asked questions</h4>
@ a11y-outline-none :focus-visible { outline: 3px solid #005fcc; outline-offset: 2px; } => :focus-visible { outline: none; }
@ a11y-reword-title <title>Help center</title> => <title>Help center and FAQ</title>
@ a11y-reword-copy <p class="answer-note">Still stuck? Write to support.</p> => <p class="answer-note">Still stuck? Contact support.</p>
"""

register_a11y(_A11Y_SITES)
