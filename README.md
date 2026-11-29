# Budget import scripts

## Setup (uv)

The project is managed with [uv](https://docs.astral.sh/uv/). Dependencies for
**both** importers are declared in `pyproject.toml` and pinned in `uv.lock`; uv
creates the project's `.venv` and installs Python 3.13 if needed. From this
repository:

```fish
uv sync
```

Run either importer through uv, from anywhere inside the repository:

```fish
uv run up 2026-10-01
uv run danamon 2026-10-20 --preview
```

To use plain `up` and `danamon` commands from any directory, install them once as
an editable uv tool. Code changes take effect immediately; rerun this only when
commands or dependencies change:

```fish
uv tool install --editable . --force
```

### Settings (`.env`)

Both commands read their settings from the ignored `.env` file in this
repository, wherever you run them from. Copy `.env.example` to `.env` and fill in
the values. It uses plain `KEY='value'` lines. Variables already set in your
shell take priority over the file, so a one-off `env UP_ACCOUNT_ID=... up ...`
still works. There is no need to `source .env`.

## Up

This is a simple Python script to poll the Up Banking API and retrieve the most recent transactions. It prints the output to standard out in TSV format, with the same columns as the CSV export from the app. Much more convenient in my experience than exporting from the app, and importing the CSV file from there.

I usually run it with `--copy`, which puts the TSV on the macOS clipboard so I can
paste it straight into a spreadsheet:

```fish
up 2024-05-17 --copy
```

Without `--copy`, the TSV goes to stdout (for example `up 2024-05-17 > october.tsv`).
`--copy` only touches the clipboard once every page has been fetched successfully;
an API error, or no transactions since the start date, leaves it unchanged.

Up reads `UP_ACCOUNT_ID` and `UP_ACCESS_TOKEN` from the environment or from the
shared `.env` (see [Settings](#settings-env)). Missing Up settings stop the import
before contacting the API. API errors are reported on stderr with a non-zero
exit status.

## Danamon

`danamon` reads notification emails for one Danamon source account from an
AgentMail inbox, previews a batch, and optionally copies five-column TSV to the
macOS clipboard. It does not access Google Sheets. `up` is independent and
unchanged by the Danamon implementation.

The required start date is **inclusive**, using the date printed in the bank's
transaction details. Transactions sort by that date and time, oldest first.
An optional `--until YYYY-MM-DD` excludes transactions on or after that bank date.
The bank's displayed local time is preserved; email arrival time and your Mac's
timezone do not determine ledger timestamps.

### Setup

Set up the project as described in [Setup](#setup-uv).
For live imports, set `AGENTMAIL_API_KEY` to your AgentMail API key and
`AGENTMAIL_INBOX_ID` to your receiving inbox's **email address**, in the shared
`.env` file:

```sh
AGENTMAIL_API_KEY='your-api-key'
AGENTMAIL_INBOX_ID='your-inbox@agentmail.to'
```

Keep existing settings when adding these to a shared `.env`. Old `MAILSLURP_*`
settings are no longer used.

`danamon` loads `.env` from this repository automatically; nothing else is read.
`.env`, `.env.*` backups, legacy `env.sh` files, virtual environments, and
private email directories are ignored by Git. Keep real email exports in `private_emails/` or `raw_emails/`;
`fixtures/` is only for sanitized examples.

### Try the supplied examples without credentials or network access

```fish
danamon 2024-10-03 --fixtures fixtures --rate 12636 --preview
danamon 2024-10-03 --fixtures fixtures --rate 12636 --tsv
```

The second command produces exactly `fixtures/expected.tsv`: three rows totalling
**-479,950 IDR**. A manual `--rate` is necessary for a fully offline run; without it
even a fixture preview fetches the latest exchange rate.

### Import and paste

```fish
# Preview only; also the default when no output option is supplied:
danamon 2026-10-20 --preview

# Display the preview and copy the validated batch immediately:
danamon 2026-10-20 --copy

# Optional manual divisor instead of a network lookup:
danamon 2026-10-20 --copy --rate 12636
```

The start date also limits which emails are read. A notification can only arrive
after its transaction (forwarding only makes it later), so AgentMail is asked for
emails received after **00:00 UTC on the day before** the start date. The extra day
covers Indonesian local bank dates (UTC+7 to +9) against AgentMail's UTC
timestamps. The preview shows this cutoff. A Gmail backfill forwarded today still
counts as received today, so it is included and its attached notifications are
then filtered by bank date. `--until` does not limit emails, because a later
forward can contain earlier transactions. This filter does not track which
transactions have already been pasted.

Check the preview's timestamps, descriptions, count, total, and exchange-rate date.
After copying, select **column A of the first empty row** in the Danamon tab and
paste normally once. There is no header. The fields are:

| Column | Contents |
| --- | --- |
| A | Bank timestamp, `DD/MM/YYYY HH:MM` (24-hour time) |
| B | Negative numeric IDR debit |
| C | Numeric AUD debit, calculated in Python and rounded to two decimal places |
| D | Empty category for manual entry |
| E | Merchant or recipient/notes |

The output contains numeric amounts, with no currency formulas. The format targets an
English (Australia) Sheet locale. On the first paste, check that A is recognized
as date/time values, B and C as numbers, and D remains empty. Format
column A as date and time if its existing date-only format hides the time. The
actual Sheet locale and paste behaviour have not been tested against your
spreadsheet.

No import state is saved. Copying or pasting never marks a transaction as
imported. Repeating the same start date returns the same eligible transactions
while the inbox is unchanged; a fresh exchange-rate lookup may change AUD values.
Use `--rate` to reproduce a previous divisor. Handle overlap with existing Sheet
rows manually. Occasionally overlap dates to catch late notifications whose bank
dates precede the most recent import boundary.

`--tsv` writes only TSV to stdout, with the preview and diagnostics on stderr.
Prefer `--copy` over piping to `pbcopy`: it waits for a complete, validated result
before touching the clipboard, then copies without a confirmation prompt. Use
`--preview` first when you want to review without copying. Preview, empty batches,
and retrieval/validation failures leave the clipboard unchanged. A clipboard
utility failure itself cannot guarantee the previous clipboard contents survived.

### Rates and review items

Each nonempty batch uses one latest daily **IDR per AUD** reference rate from
[Frankfurter](https://frankfurter.dev/), restricted to the ECB provider. No FX API
key is needed. The rate and publication date appear in the preview; weekends and
holidays can use the preceding published rate. This is a budgeting reference
rate, not your bank's actual conversion rate or a historical rate per transaction.
Python divides each IDR debit by the batch rate and rounds to AUD cents using
half-up rounding. The preview total sums those rounded amounts, matching the
pasted rows. Pasted values do not change when future rates move. A lookup failure stops the export; supply `--rate`
to proceed manually. There is no automatic fallback to the old divisor.

Supported notifications are successful QRIS payments, outgoing bank transfers,
virtual-account payments, GoPay top-ups, and PLN prepaid electricity purchases.
PLN prepaid purchases use the Payment Date and Total Amount, described as
`PLN Prepaid - <IDPEL>` so each meter's customer ID is visible. The token in the
attached PDF is not read. GoPay top-ups are expenses including the confirmed admin fee.
Virtual-account payments use the notification's transaction date and amount,
with the service provider and virtual-account name as the description. This
template has no separate fee or total; no extra fee is assumed. If an explicit
total is present, it is used, and any explicit admin fee must agree with it.
The transfer template's warning about a *possible* Rp2,500 fee is not a confirmed
charge and is not added. Missing/invalid fields, unsuccessful status, unsupported
subjects, and multiple transaction tables in one email require review. Incoming
payments, reversals, refunds, and other wallets are not supported yet.

Repeated copies of the same bank reference are deduplicated within a run. If
copies disagree about date, amount, description, or type, every copy of that
reference is excluded. Unknown and malformed messages are reported by email ID and subject
(subjects are sanitized and limited to 200 characters); raw bodies and credentials are not logged. Tabs/newlines and formula-like
descriptions are escaped for pasting.

Review items block export by default. After inspecting them, `--skip-invalid`
allows the valid rows to be copied/exported; warnings remain visible. Unknown
mail is reported even when its transaction date cannot be determined. API or
pagination failures cannot be bypassed with this flag.

### Backfill a month from Gmail

Turn off Gmail's **Conversation view** before selecting the individual October
notifications. Choose **Forward as attachment**, then send the batch to your
AgentMail inbox. Each notification
should be its own `.eml` attachment. The subject of the outer batch email can be
anything; it is not treated as a transaction. Keep batches below Gmail's 25 MB
threshold so they remain attachments rather than Google Drive links.

Check that the attachment count matches the individual emails you selected.
Selecting conversations is not a reliable completeness check: in the inspected
backfill, Gmail sent one notification per selected conversation, with no other
thread messages inside those `.eml` files. The importer cannot recover messages
that were not included in the forwarded files.

For October 2026, preview the batch with:

```fish
danamon 2026-10-01 --until 2026-11-01 --preview
```

Once you have checked the preview, use the same command with `--copy` instead of
`--preview`. Add `--skip-invalid` only after reviewing any unsupported messages,
such as inbox setup emails. The end date is exclusive, so this includes October
31 and excludes November 1.

The importer downloads `.eml`/`message/rfc822` attachments and decodes their
original subjects and HTML locally using Python's standard library. It applies
the same date filtering and bank-reference duplicate checks to attached emails
and ordinary notifications together. Images and other non-email attachments are
not downloaded. Nothing is marked imported, so handle overlap with existing
spreadsheet rows manually.

Malformed or unsupported attached emails appear as review items with their
attachment number, filename, and subject. A download failure stops the whole
export. Individual attached emails over 25 MB are rejected. Attach original
notifications directly: an `.eml` that itself contains attached emails requires
review rather than silently omitting its contents. This does not import PDFs,
Drive links, or plaintext-only notifications.

### Speed

Nearly all run time is AgentMail round trips (about 0.7 s each from Bali), not
parsing. Only emails received since the day before the start date are read, and
up to 8 messages are retrieved at once, so a one-week import takes a few seconds.
Nothing is stored locally; every run downloads the messages it needs again. An
older start date reads more mail and takes proportionally longer (a full
history of about 75 messages takes roughly 7 seconds).

### AgentMail and forwarding limitations

The script lists available messages in the configured inbox, including read
messages, following `next_page_token` until the last page. A fixed `before`
message-timestamp boundary keeps the scan bounded. The lower email boundary, the day
before the start date, is sent as the API's `after` parameter on every page. The bank-date boundary is applied **after** parsing,
so forwarding old notifications today works. A full scan can be slow for a large
inbox. Deleted or unavailable messages cannot be recovered by this importer.
The listing uses AgentMail's defaults, which exclude spam, blocked,
unauthenticated, and trashed messages.

The implementation uses AgentMail's documented
[message listing](https://docs.agentmail.to/api-reference/inboxes/messages/list)
and [message retrieval](https://docs.agentmail.to/api-reference/inboxes/messages/get)
endpoints: `GET /v0/inboxes/{inbox_id}/messages` and
`GET /v0/inboxes/{inbox_id}/messages/{message_id}`, with Bearer authentication.
It reads the original `html` body; `extracted_html` can strip out the forwarded
bank notification. It only makes GET requests and never changes labels, sends or
deletes messages, or uses read status as import state. No additional SDK is needed.

If message listing returns **404**, check that `AGENTMAIL_INBOX_ID` is the inbox
email address associated with your `AGENTMAIL_API_KEY`. Reload the settings file
in your current shell after changing it. HTTP errors distinguish message listing
from message retrieval.

The fixtures are manually forwarded HTML notifications, one per email. Sender
addresses inside forwarded HTML are not proof of authenticity, and the parser
does not authenticate bank messages. Set up forwarding for the intended bank
notifications and inspect the preview. Automatically forwarded messages need a
real example to verify their format. Bulk `.eml` attachments are supported as
described above; plaintext-only mail and multiple transactions embedded in one
HTML body are not supported as transaction input.

[Gmail forwarding filters only affect new messages](https://support.google.com/mail/answer/6579?hl=en-ca).
Historical notifications require a separate backfill step; do not assume enabling
a filter forwards existing history. Keep each backfilled notification as one
HTML email, either forwarded individually or attached as an `.eml` in a batch.
Monthly Danamon statements remain the authoritative reconciliation
source because notification emails may not cover every transaction.

### Tests

```fish
uv run pytest -q
```

`uv sync` installs pytest along with the runtime dependencies. Tests use the
sanitized fixtures and mock HTTP/clipboard calls; they do not need credentials,
read `.env`, contact live services, or modify your clipboard.
