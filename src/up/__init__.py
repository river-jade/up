#!/usr/bin/env python3
"""Print Up Bank transactions since a date as TSV, or copy them to the clipboard."""

import argparse
import io
import os
import csv
import subprocess

from decimal import Decimal
from pathlib import Path
import requests
import sys
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from pymaybe import maybe

# The project's .env (src/up/__init__.py -> repository root). Variables
# already set in the environment take priority over the file.
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def convert_json_to_csv(start_date, out=None):
    """Write TSV rows for transactions since start_date to out (default stdout).

    Returns the number of rows written. Nothing is written unless every page
    was fetched successfully.
    """
    account_id = os.getenv('UP_ACCOUNT_ID')
    access_token = os.getenv('UP_ACCESS_TOKEN')

    if not access_token:
        print("UP_ACCESS_TOKEN environment variable is not set.", file=sys.stderr)
        sys.exit(1)

    if not account_id:
        print("UP_ACCOUNT_ID environment variable is not set.", file=sys.stderr)
        sys.exit(1)

    base_url = f"https://api.up.com.au/api/v1/accounts/{account_id}/transactions"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json"
    }
    params = {
        "filter[since]": start_date,
        "page[size]": 100
    }

    writer = csv.writer(sys.stdout if out is None else out, delimiter='\t')
    # Expected CSV Headers (for documentation):
    # Time, BSB / Account Number, Account name, Transaction Type, Payee, Description, Category,
    # Tags, Subtotal (AUD), Currency, Subtotal (Transaction Currency), Round Up (AUD), Total (AUD),
    # Payment Method, Settled Date
    to_print = []
    while True:
        response = requests.get(base_url, headers=headers, params=params)
        if response.status_code != 200:
            print(f"Failed to fetch transactions (HTTP {response.status_code}): {response.text}",
                  file=sys.stderr)
            sys.exit(1)

        data = response.json()
        transactions = data['data']
        for transaction in transactions:
            transaction_time = transaction['attributes']['createdAt']
            payee = transaction['attributes']['description']
            description = transaction['attributes']['message']
            currency = maybe(transaction['attributes'])['foreignAmount']['currencyCode'].or_else(
                transaction['attributes']['amount']['currencyCode'])
            subtotal_aud = Decimal(transaction['attributes']['amount']['value'])
            subtotal_transaction_currency = maybe(transaction['attributes'])['foreignAmount']['value'].or_else(
                subtotal_aud)
            round_up_aud = Decimal(maybe(transaction['attributes']['roundUp'])['amount'].or_else(0))
            total_aud = subtotal_aud + round_up_aud
            payment_method = ''  # Payment method might not be available in Up Bank transactions
            settled_date = convert_from_rfc3339(transaction['attributes']['settledAt'])

            to_print.append([transaction_time, payee, description, currency, subtotal_transaction_currency, total_aud, settled_date])

        if data['links']['next']:
            base_url = data['links']['next']

            params = None  # Use next_url for pagination
        else:
            break
    for row in reversed(to_print):
        writer.writerow(row)
    return len(to_print)


EASTERN_AUSTRALIA = ZoneInfo("Australia/Sydney")

def convert_to_rfc3339(date_str):
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    dt = dt.replace(tzinfo=EASTERN_AUSTRALIA)
    return dt.isoformat()


def convert_from_rfc3339(rfc3339_str):
    if not rfc3339_str:
        return ""
    # Parse the RFC 3339 formatted string into a datetime object
    dt = datetime.fromisoformat(rfc3339_str.replace("Z", "+00:00"))

    # Convert to local timezone
    local_dt = dt.astimezone()

    # Convert the datetime object to a string in yyyy-mm-dd format
    date_str = local_dt.strftime("%Y-%m-%d")

    return date_str


def start_date_arg(value):
    try:
        return convert_to_rfc3339(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD, got {value!r}") from None


def copy_to_clipboard(text):
    subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True, timeout=10)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="up", description=__doc__)
    parser.add_argument("since", type=start_date_arg,
                        help="first day to include, YYYY-MM-DD (Sydney time)")
    parser.add_argument("--copy", action="store_true",
                        help="copy the TSV to the clipboard instead of printing it")
    args = parser.parse_args(argv)

    if not args.copy:
        convert_json_to_csv(args.since)
        return 0

    buffer = io.StringIO()
    rows = convert_json_to_csv(args.since, out=buffer)
    if not rows:
        print("No transactions. Clipboard unchanged.", file=sys.stderr)
        return 0
    try:
        copy_to_clipboard(buffer.getvalue())
    except (OSError, subprocess.SubprocessError):
        print("Error: pbcopy failed or is unavailable; run without --copy to print instead.",
              file=sys.stderr)
        return 1
    print(f"Copied {rows} rows to the clipboard.", file=sys.stderr)
    return 0


def cli():
    """Command-line entry point: load settings from the project's .env, then run."""
    load_dotenv(ENV_FILE)
    sys.exit(main())


if __name__ == "__main__":
    cli()
