import csv
import io
import json
from datetime import datetime
from decimal import Decimal
from email.message import EmailMessage

import pytest

import danamon as d
from test_danamon import FIXTURES, RATE, SINCE, change_field


def pln_prepaid():
    return json.loads((FIXTURES / 'pln_prepaid' / 'purchase.json').read_text())


def test_pln_prepaid_fixture_and_tsv():
    transaction = d.parse_email(pln_prepaid())
    assert transaction.kind == 'pln_prepaid'
    assert transaction.reference == 'PLN-EXAMPLE-001'
    assert transaction.occurred_at == datetime(2024, 10, 24, 7, 15)
    assert transaction.amount == Decimal('-203000')
    assert transaction.description == 'PLN Prepaid - 00000000000'
    row = next(csv.reader(io.StringIO(d.to_tsv([transaction], RATE)), delimiter='\t'))
    assert row == ['24/10/2024 07:15', '-203000', '-16.07', '', transaction.description]


def test_missing_customer_id_still_imports():
    message = change_field(pln_prepaid(), 'IPDEL', None)
    assert d.parse_email(message).description == 'PLN Prepaid'


@pytest.mark.parametrize('label,value', [
    ('Status', 'Failed'), ('Status', None),
    ('Bank Ref', None), ('Bank Ref', '=bad'),
    ('Payment Date', None), ('Payment Date', '31 October 2024, 25:00'),
    ('Total Amount', None), ('Total Amount', 'Rp0'), ('Total Amount', '203,000'),
    ('Product', None), ('Product', 'PLN Postpaid'),
])
def test_pln_prepaid_invalid_fields_require_review(label, value):
    batch = d.build_batch([change_field(pln_prepaid(), label, value)], SINCE)
    assert not batch.transactions
    assert len(batch.issues) == 1
    assert 'PLN Prepaid Purchase Successful' in batch.issues[0]


def test_explicit_amount_and_fee_must_match_total():
    message = pln_prepaid()
    message['body'] = message['body'].replace('<tr><td style="padding: 10px 0;">Total Amount',
        '<tr><td>Amount</td><td>Rp200.000</td></tr>'
        '<tr><td>Admin Fee</td><td>Rp3.000</td></tr>'
        '<tr><td style="padding: 10px 0;">Total Amount')
    assert d.parse_email(message).amount == Decimal('-203000')
    message['body'] = message['body'].replace('Rp3.000', 'Rp2.500')
    assert d.build_batch([message], SINCE).issues


def test_pln_prepaid_eml_with_pdf_attachment():
    original = pln_prepaid()
    attached = EmailMessage()
    attached['Subject'] = original['subject']
    attached.set_content(original['body'], subtype='html')
    attached.add_attachment(b'%PDF-1.4 sample', maintype='application', subtype='pdf',
                            filename='PLN Prepaid_2024-10-24.pdf')
    batch = d.build_batch([original, d.parse_eml(attached.as_bytes(), 'attachment 1')], SINCE)
    assert batch.issues == []
    assert len(batch.transactions) == 1
    assert batch.duplicates == 1
