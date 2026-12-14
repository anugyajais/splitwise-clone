import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from expenses.models import StagedExpense


def upload(client, content, name='expenses_export.csv'):
    return client.post(
        '/api/upload-csv/', {'file': SimpleUploadedFile(name, content)}, format='multipart'
    )


@pytest.mark.parametrize('method,url', [
    ('post', '/api/upload-csv/'),
    ('get', '/api/staged-expenses/'),
    ('get', '/api/groups/'),
    ('get', '/api/expenses/'),
])
def test_anonymous_requests_are_rejected(client_for, method, url, db):
    assert getattr(client_for(), method)(url).status_code == 401


def test_sample_csv_report(client_for, aisha, sample_csv_bytes):
    response = upload(client_for(aisha), sample_csv_bytes)

    assert response.status_code == 200, response.data
    # 42 rows; the zero-amount row is skipped and reported, not staged.
    assert response.data['total_rows'] == 42
    assert response.data['staged'] == 41
    assert response.data['anomalies_detected'] == 6
    assert StagedExpense.objects.filter(uploaded_by=aisha).count() == 41


def test_uploads_do_not_touch_other_users_rows(client_for, aisha, rohan, sample_csv_bytes):
    """Every upload used to delete every user's staged rows."""
    upload(client_for(aisha), sample_csv_bytes)
    upload(client_for(rohan), sample_csv_bytes)
    upload(client_for(rohan), sample_csv_bytes)  # re-upload replaces only Rohan's own rows

    assert StagedExpense.objects.filter(uploaded_by=aisha).count() == 41
    assert StagedExpense.objects.filter(uploaded_by=rohan).count() == 41


def test_staged_rows_are_private_and_read_only(client_for, aisha, rohan, sample_csv_bytes):
    upload(client_for(aisha), sample_csv_bytes)
    row = StagedExpense.objects.filter(status='PENDING').first()

    assert client_for(rohan).get('/api/staged-expenses/').data == []
    assert client_for(rohan).get(f'/api/staged-expenses/{row.id}/').status_code == 404

    aisha_client = client_for(aisha)
    pending = aisha_client.get('/api/staged-expenses/?status=PENDING').data
    assert len(pending) == 6
    assert 'uploaded_by' not in pending[0]
    assert aisha_client.delete(f'/api/staged-expenses/{row.id}/').status_code == 405


def test_short_rows_do_not_crash(client_for, aisha):
    content = (
        b'date,description,paid_by,amount,currency,split_type,split_with,split_details,notes\n'
        b'2/1/2026,Rent,Aisha\n'
    )
    response = upload(client_for(aisha), content)
    assert response.status_code == 200, response.data
    assert response.data['staged'] == 1


def test_excel_byte_order_mark_is_accepted(client_for, aisha, sample_csv_bytes):
    response = upload(client_for(aisha), b'\xef\xbb\xbf' + sample_csv_bytes)
    assert response.status_code == 200
    assert response.data['total_rows'] == 42


@pytest.mark.parametrize('content,name,message', [
    (b'just,some,columns\n1,2,3\n', 'x.csv', 'missing these columns'),
    ('date,description\n'.encode('utf-16'), 'x.csv', 'not UTF-8'),
    (b'hello', 'notes.txt', 'must be a CSV'),
])
def test_bad_files_get_a_clear_400(client_for, aisha, content, name, message):
    response = upload(client_for(aisha), content, name=name)
    assert response.status_code == 400
    assert message in response.data['error']


def test_failed_upload_keeps_previous_staging(client_for, aisha, sample_csv_bytes):
    client = client_for(aisha)
    upload(client, sample_csv_bytes)
    upload(client, b'wrong,header\n')
    assert StagedExpense.objects.filter(uploaded_by=aisha).count() == 41


def test_oversized_upload_rejected(client_for, aisha, settings):
    settings.IMPORT_MAX_UPLOAD_BYTES = 10
    response = upload(client_for(aisha), b'date,description\n' * 5)
    assert response.status_code == 400
    assert 'too large' in response.data['error']
