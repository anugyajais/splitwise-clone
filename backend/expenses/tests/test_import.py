"""The importer: detection (docs/import-anomalies.md), review actions, commit, report."""

import datetime
import json
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from expenses.models import (
    ActivityEvent,
    Expense,
    FxRate,
    GroupMembership,
    ImportBatch,
    ImportRow,
    NameAlias,
    Settlement,
)

D = datetime.date
GOLDEN = json.loads((Path(__file__).parent / 'fixtures' / 'golden_import.json').read_text(encoding='utf-8'))
HEADER = b'date,description,paid_by,amount,currency,split_type,split_with,split_details,notes\n'


@pytest.fixture
def household(make_user, make_group):
    """The flat from the brief, with the membership periods in docs/import-anomalies.md."""
    people = {}
    for name in ['Aisha', 'Rohan', 'Priya', 'Meera', 'Dev', 'Sam']:
        user = make_user(name.lower())
        user.profile.display_name = name
        user.profile.save()
        people[name] = user
    group = make_group('Flat', [people['Aisha'], people['Rohan'], people['Priya']])
    for name, periods in GOLDEN['assumptions']['memberships'].items():
        for joined, left in periods:
            if name in ('Aisha', 'Rohan', 'Priya'):
                continue
            GroupMembership.objects.create(
                group=group, user=people[name], joined_on=D.fromisoformat(joined),
                left_on=D.fromisoformat(left) if left else None,
            )
    FxRate.objects.create(from_currency='USD', to_currency='INR', date=D(2026, 3, 1),
                          rate=Decimal(GOLDEN['assumptions']['usd_to_inr']))
    return group, people


def upload(client, group, content, name='expenses_export.csv'):
    return client.post(f'/api/groups/{group.id}/imports/',
                       {'file': SimpleUploadedFile(name, content)}, format='multipart')


@pytest.fixture
def sample_batch(household, client_for, sample_csv_bytes):
    group, people = household
    response = upload(client_for(people['Aisha']), group, sample_csv_bytes)
    assert response.status_code == 201, response.data
    return ImportBatch.objects.get(pk=response.data['id'])


def rows_by_line(batch):
    return {row.line_number: row for row in batch.rows.all()}


def codes_by_line(batch):
    found = {}
    for row in batch.rows.all():
        for anomaly in row.anomalies:
            found.setdefault(anomaly['code'], []).append(row.line_number)
    return {code: sorted(lines) for code, lines in found.items()}


# --- Detection ------------------------------------------------------------------------------

CATALOGUE = {
    'MISSING_PAYER': [13],
    'SETTLEMENT_AS_EXPENSE': [14],
    'PERSONAL_TRANSFER': [38],
    'PERCENT_NOT_100': [15, 32],
    'NEGATIVE_AMOUNT': [26],
    'ZERO_AMOUNT': [31],
    'MISSING_CURRENCY': [28],
    'FOREIGN_CURRENCY': [20, 21, 23, 26],
    'THOUSANDS_SEPARATOR': [7],
    'EXCESS_PRECISION': [10],
    'PAYER_NAME_CASE': [9, 27],
    'PAYER_NAME_UNKNOWN': [11],
    'DATE_FORMAT_MIXED': [2, 3, 4, 5, 6, 7, 8, 18, 19, 20, 21, 22, 23, 24, 25, 26, 35, 36, 37, 38, 39, 40],
    'DATE_AMBIGUOUS': [16, 34],
    'DATE_NO_YEAR': [27],
    'DUPLICATE_SAME_AMOUNT': [5, 6],
    'DUPLICATE_CONFLICT': [24, 25],
    'NON_MEMBER_PARTICIPANT': [23],
    'OUTSIDE_MEMBERSHIP': [36],
    'SPLIT_TYPE_CONFLICT': [42],
}


def test_sample_csv_detects_every_catalogued_anomaly(sample_batch):
    """Acceptance criterion 2: every problem in the catalogue is found, on the right lines, and nothing else."""
    assert codes_by_line(sample_batch) == CATALOGUE
    assert sample_batch.rows.count() == 42


def test_nothing_reaches_the_ledger_before_commit(sample_batch):
    assert Expense.objects.count() == 0
    assert Settlement.objects.count() == 0
    assert sample_batch.status == 'REVIEW'


def test_date_runs(sample_batch):
    runs = [(r['first_line'], r['last_line'], r['format'], r['boundary_lines']) for r in sample_batch.meta['date_runs']]
    assert runs == [(2, 15, 'MDY', []), (16, 33, 'DMY', [16]), (34, 43, 'MDY', [34])]
    rows = rows_by_line(sample_batch)
    assert rows[16].parsed['draft']['date'] == '2026-03-01'   # "March rent" -> 1 Mar, not 3 Jan
    assert rows[34].parsed['draft']['date'] == '2026-04-05'   # between runs -> 5 Apr
    assert rows[27].parsed['draft']['date'] == '2026-03-14'   # 14-Mar gets the neighbours' year


def test_auto_fixes_are_logged_not_reviewed(sample_batch):
    rows = rows_by_line(sample_batch)
    assert rows[7].parsed['draft']['amount'] == '1200'
    seven = {a['code']: a for a in rows[7].anomalies}
    assert seven['THOUSANDS_SEPARATOR']['handling'] == 'AUTO'
    assert rows[9].status == 'CLEAN'   # 'priya' matched to Priya automatically
    assert rows[9].anomalies[0]['message'] == "Matched 'priya' to Priya."
    assert rows[20].parsed['draft']['fx_rate'] == '86.50000000'


def test_suggestions(sample_batch, household):
    _, people = household
    rows = rows_by_line(sample_batch)
    assert rows[10].parsed['proposal']['amount'] == '900.00'
    assert rows[14].parsed['proposal']['kind'] == 'SETTLEMENT'
    assert rows[14].parsed['proposal']['from_user'] == people['Rohan'].pk
    assert rows[6].parsed['proposal']['kind'] == 'SKIP'          # keep line 5, which has notes
    assert rows[5].parsed['proposal']['kind'] == 'EXPENSE'
    assert rows[6].duplicate_of == rows[5]
    assert rows[28].parsed['proposal']['currency'] == 'INR'
    assert rows[31].parsed['proposal']['kind'] == 'SKIP'
    assert rows[15].parsed['proposal']['split_type'] == 'SHARES'  # 30:30:30:20 scaled to 100%
    assert [s['user_id'] for s in rows[36].parsed['proposal']['splits']] == [
        people['Aisha'].pk, people['Rohan'].pk, people['Priya'].pk,
    ]
    assert rows[11].parsed['proposal']['paid_by'] == people['Priya'].pk
    for line in (13, 23, 24, 25, 38):  # no default: a person must decide
        assert rows[line].parsed['proposal'] is None
    assert rows[26].parsed['proposal'] is None  # the refund waits for line 23


# --- Golden test (acceptance criterion 3) -------------------------------------------------


def resolve_with_documented_defaults(client, batch):
    for run in batch.meta['date_runs']:
        assert client.post(f"/api/imports/{batch.id}/runs/{run['id']}/approve/").status_code == 200
    decisions = GOLDEN['decisions_without_a_default']
    for row in batch.rows.order_by('line_number'):
        row.refresh_from_db()
        if row.status != 'NEEDS_REVIEW':
            continue
        decision = decisions.get(str(row.line_number))
        url = f"/api/imports/{batch.id}/rows/{row.id}/"
        if decision == 'reject':
            response = client.post(url + 'reject/', {'reason': 'golden test'}, format='json')
        elif decision:
            option = next(o for a in row.anomalies for o in a.get('options', []) if o['label'].startswith(decision))
            response = client.post(url + 'approve/', {'values': option['values'], 'choice': option['label']}, format='json')
        else:
            assert row.parsed['proposal'] is not None, f"line {row.line_number} has no suggested fix"
            response = client.post(url + 'approve/', format='json')
        assert response.status_code == 200, (row.line_number, response.data)


def test_golden_import(sample_batch, household, client_for):
    """Import expenses_export.csv as provided, apply the documented default for every anomaly,
    and check each member's balance against the independently worked-out reference."""
    group, people = household
    client = client_for(people['Aisha'])
    resolve_with_documented_defaults(client, sample_batch)

    response = client.post(f'/api/imports/{sample_batch.id}/commit/')
    assert response.status_code == 200, response.data
    assert response.data == {'expenses': 36, 'settlements': 1, 'skipped': 5}

    balances = client.get(f'/api/groups/{group.id}/balances/').data
    nets = {b['user']['display_name']: b['net'] for b in balances['balances']}
    assert nets == GOLDEN['expected_net_inr']

    # Every balance is traceable: the breakdown terms add up to the net.
    for entry in balances['balances']:
        terms = balances['breakdown'][str(entry['user']['id'])]
        assert sum(Decimal(t['base_amount']) for t in terms) == Decimal(entry['net'])

    # Per-line effects match the reference too, not just the totals.
    by_line = {line['line']: line['effect_inr'] for line in GOLDEN['lines']}
    for expense in Expense.objects.select_related('import_row'):
        breakdown = {
            people_name: next(
                (t['base_amount'] for t in balances['breakdown'][str(people[people_name].pk)]
                 if t['type'] == 'expense' and t['id'] == expense.pk), None)
            for people_name in by_line[expense.import_row.line_number]
        }
        assert breakdown == by_line[expense.import_row.line_number], expense.import_row.line_number

    batch = ImportBatch.objects.get(pk=sample_batch.pk)
    assert batch.status == 'COMMITTED'
    assert batch.rows.filter(status='COMMITTED').count() == 37
    assert batch.rows.filter(status='REJECTED').count() == 5
    assert Expense.objects.filter(source='IMPORT').count() == 36
    assert ActivityEvent.objects.filter(target_type='import').get().summary == (
        'imported 36 expenses and 1 payments from expenses_export.csv'
    )

    report = client.get(f'/api/imports/{sample_batch.id}/report/').data
    assert len(report['rows']) == 42
    line_13 = next(r for r in report['rows'] if r['line'] == 13)
    assert line_13['decided_by'] == 'Aisha'
    assert line_13['action'].startswith('Rejected')
    assert next(r for r in report['rows'] if r['line'] == 7)['action'] == 'Imported as written with automatic fixes'
    assert all(run['approved_by_name'] == 'Aisha' for run in report['date_runs'])


# --- Review actions ---------------------------------------------------------------------


def test_commit_refuses_while_rows_need_review(sample_batch, household, client_for):
    _, people = household
    response = client_for(people['Aisha']).post(f'/api/imports/{sample_batch.id}/commit/')
    assert response.status_code == 400
    assert 'still need a decision' in str(response.data['detail'])
    assert Expense.objects.count() == 0


def test_commit_is_all_or_nothing(household, client_for):
    group, people = household
    content = HEADER + (
        b'2026-02-03,Groceries,Priya,300,INR,equal,Aisha;Rohan;Priya,,\n'
        b'2026-02-04,Snacks,Aisha,90,INR,equal,Aisha;Sam,,\n'
    )
    client = client_for(people['Aisha'])
    batch = ImportBatch.objects.get(pk=upload(client, group, content).data['id'])
    rows = rows_by_line(batch)
    assert rows[2].status == 'CLEAN'
    assert rows[3].status == 'NEEDS_REVIEW'          # Sam wasn't a member in February
    client.post(f'/api/imports/{batch.id}/rows/{rows[3].id}/approve/', format='json')  # drop Sam

    # Membership changes after approval, so the approved row is no longer valid.
    GroupMembership.objects.filter(group=group, user=people['Aisha']).update(joined_on=D(2026, 3, 1))
    response = client.post(f'/api/imports/{batch.id}/commit/')

    assert response.status_code == 400
    assert Expense.objects.count() == 0
    assert ImportBatch.objects.get(pk=batch.pk).status == 'REVIEW'


def test_same_file_twice_is_detected(household, client_for, sample_csv_bytes):
    group, people = household
    client = client_for(people['Aisha'])
    first = upload(client, group, sample_csv_bytes)
    second = upload(client, group, sample_csv_bytes)
    assert second.status_code == 400
    assert f"import #{first.data['id']}" in str(second.data['detail'])

    client.post(f"/api/imports/{first.data['id']}/discard/")
    assert upload(client, group, sample_csv_bytes).status_code == 201


def test_map_name_saves_alias_and_resolves_rows(sample_batch, household, client_for):
    _, people = household
    client = client_for(people['Aisha'])
    response = client.post(f'/api/imports/{sample_batch.id}/names/',
                           {'raw_name': 'Priya S', 'user_id': people['Priya'].pk}, format='json')
    assert response.status_code == 200, response.data
    assert NameAlias.objects.get(raw_name='priya s').user == people['Priya']
    row = rows_by_line(sample_batch)[11]
    unknown = next(a for a in row.anomalies if a['code'] == 'PAYER_NAME_UNKNOWN')
    assert unknown['resolved'] is True


def test_accepting_a_name_suggestion_saves_it_for_the_group(sample_batch, household, client_for):
    group, people = household
    client = client_for(people['Aisha'])
    row = rows_by_line(sample_batch)[11]
    assert client.post(f'/api/imports/{sample_batch.id}/rows/{row.id}/approve/').status_code == 200
    assert NameAlias.objects.filter(group=group, raw_name='priya s', user=people['Priya']).exists()


def test_add_guest_from_names_step(sample_batch, household, client_for):
    _, people = household
    client = client_for(people['Aisha'])
    response = client.post(f'/api/imports/{sample_batch.id}/names/', {
        'raw_name': "Dev's friend Kabir",
        'create': {'display_name': 'Kabir', 'joined_on': '2026-03-11', 'left_on': '2026-03-11'},
    }, format='json')
    assert response.status_code == 200, response.data
    row = rows_by_line(sample_batch)[23]
    assert 'NON_MEMBER_PARTICIPANT' not in {a['code'] for a in row.anomalies}
    kabir = next(n for n in response.data if n['key'] == "dev's friend kabir")
    assert kabir['user_id'] is not None


def test_names_overview_flags_dates_outside_membership(sample_batch, household, client_for):
    _, people = household
    GroupMembership.objects.filter(user=people['Sam']).update(joined_on=D(2026, 4, 12))
    names = client_for(people['Aisha']).get(f'/api/imports/{sample_batch.id}/names/').data
    sam = next(n for n in names if n['key'] == 'sam')
    assert sam['dates_outside_membership'] == ['2026-04-08', '2026-04-10']
    assert next(n for n in names if n['key'] == 'priya s')['suggested_user_id'] == people['Priya'].pk


def test_refund_mirrors_the_decided_original(sample_batch, household, client_for):
    _, people = household
    client = client_for(people['Aisha'])
    row23 = rows_by_line(sample_batch)[23]
    option = next(o for a in row23.anomalies for o in a.get('options', []) if o['label'].startswith('Leave'))
    client.post(f'/api/imports/{sample_batch.id}/rows/{row23.id}/approve/', {'values': option['values']}, format='json')

    row26 = rows_by_line(sample_batch)[26]
    proposal = row26.parsed['proposal']
    assert proposal['amount'] == '-30'
    assert proposal['split_type'] == 'EQUAL'
    assert len(proposal['splits']) == 4


def test_approve_run_with_a_different_format(sample_batch, household, client_for):
    _, people = household
    client = client_for(people['Aisha'])
    response = client.post(f'/api/imports/{sample_batch.id}/runs/0/approve/', {'format': 'DMY'}, format='json')
    assert response.status_code == 200
    rows = rows_by_line(sample_batch)
    assert rows[3].parsed['draft']['date'] == '2026-03-02'
    mixed = next(a for a in rows[3].anomalies if a['code'] == 'DATE_FORMAT_MIXED')
    assert mixed['resolved'] is True


def test_edit_and_approve_validates(sample_batch, household, client_for):
    _, people = household
    client = client_for(people['Aisha'])
    row = rows_by_line(sample_batch)[13]
    values = dict(row.parsed['draft'], paid_by=people['Sam'].pk)   # Sam joined in April
    response = client.post(f'/api/imports/{sample_batch.id}/rows/{row.id}/approve/', {'values': values}, format='json')
    assert response.status_code == 400
    assert 'Not members of this group on 2026-02-22' in str(response.data['detail'])

    values['paid_by'] = people['Meera'].pk
    response = client.post(f'/api/imports/{sample_batch.id}/rows/{row.id}/approve/', {'values': values}, format='json')
    assert response.status_code == 200
    assert response.data['resolution']['_action'] == 'EDITED'
    assert response.data['resolved_by']['username'] == 'aisha'


def test_reject_and_reopen(sample_batch, household, client_for):
    _, people = household
    client = client_for(people['Aisha'])
    row = rows_by_line(sample_batch)[31]
    base = f'/api/imports/{sample_batch.id}/rows/{row.id}/'
    assert client.post(base + 'reject/').data['status'] == 'REJECTED'
    assert client.post(base + 'approve/').status_code == 400   # already decided
    assert client.post(base + 'reopen/').data['status'] == 'NEEDS_REVIEW'


def test_only_admins_act_but_members_can_look(sample_batch, household, client_for, outsider):
    _, people = household
    rohan = client_for(people['Rohan'])
    row = rows_by_line(sample_batch)[31]
    assert rohan.get(f'/api/imports/{sample_batch.id}/rows/').status_code == 200
    assert rohan.post(f'/api/imports/{sample_batch.id}/rows/{row.id}/reject/').status_code == 403
    assert rohan.post(f'/api/imports/{sample_batch.id}/commit/').status_code == 403
    assert client_for(outsider).get(f'/api/imports/{sample_batch.id}/').status_code == 404


def test_members_cannot_upload(household, client_for, sample_csv_bytes):
    group, people = household
    assert upload(client_for(people['Rohan']), group, sample_csv_bytes).status_code == 403


# --- File handling ------------------------------------------------------------------------


def test_short_rows_do_not_crash(household, client_for):
    group, people = household
    response = upload(client_for(people['Aisha']), group, HEADER + b'2/1/2026,Rent,Aisha\n')
    assert response.status_code == 201, response.data
    row = ImportRow.objects.get()
    assert 'INVALID_AMOUNT' in {a['code'] for a in row.anomalies}


def test_excel_byte_order_mark_is_accepted(household, client_for, sample_csv_bytes):
    group, people = household
    response = upload(client_for(people['Aisha']), group, b'\xef\xbb\xbf' + sample_csv_bytes)
    assert response.status_code == 201
    assert ImportRow.objects.count() == 42


@pytest.mark.parametrize('content,name,message', [
    (b'just,some,columns\n1,2,3\n', 'x.csv', 'missing these columns'),
    ('date,description\n'.encode('utf-16'), 'x.csv', 'not UTF-8'),
    (b'hello', 'notes.txt', 'must be a .csv'),
    (HEADER, 'x.csv', 'no rows'),
])
def test_bad_files_get_a_clear_400(household, client_for, content, name, message):
    group, people = household
    response = upload(client_for(people['Aisha']), group, content, name=name)
    assert response.status_code == 400
    assert message in str(response.data['file'])


def test_oversized_upload_rejected(household, client_for, settings):
    group, people = household
    settings.IMPORT_MAX_UPLOAD_BYTES = 10
    response = upload(client_for(people['Aisha']), group, HEADER * 5)
    assert response.status_code == 400
    assert 'too large' in str(response.data['file'])


def test_anonymous_requests_are_rejected(client_for, db):
    for url in ('/api/groups/', '/api/expenses/', '/api/imports/', '/api/auth/me/'):
        assert client_for().get(url).status_code == 401
