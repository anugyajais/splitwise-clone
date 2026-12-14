from expenses.models import Settlement


def settlement_payload(group, payee, **overrides):
    payload = {
        'group': group.id,
        'payee_id': payee.id,
        'amount': '5000',
        'currency': 'INR',
        'date': '2026-02-25',
    }
    payload.update(overrides)
    return payload


def test_record_settlement(client_for, flat, aisha, rohan):
    response = client_for(rohan).post(
        '/api/settlements/', settlement_payload(flat, aisha), format='json'
    )

    assert response.status_code == 201, response.data
    assert response.data['payer']['username'] == 'rohan'
    assert response.data['payee']['username'] == 'aisha'
    assert response.data['amount'] == '5000.00'


def test_settlement_list_does_not_crash(client_for, flat, aisha, rohan):
    """The serializer used to name a `settled_at` field that doesn't exist."""
    client_for(rohan).post('/api/settlements/', settlement_payload(flat, aisha), format='json')

    response = client_for(aisha).get('/api/settlements/')

    assert response.status_code == 200
    assert response.data[0]['date'] == '2026-02-25'


def test_cannot_pay_yourself(client_for, flat, aisha):
    response = client_for(aisha).post(
        '/api/settlements/', settlement_payload(flat, aisha), format='json'
    )
    assert response.status_code == 400
    assert 'payee_id' in response.data


def test_payee_must_be_in_the_group(client_for, flat, aisha, outsider):
    response = client_for(aisha).post(
        '/api/settlements/', settlement_payload(flat, outsider), format='json'
    )
    assert response.status_code == 400
    assert 'payee_id' in response.data


def test_amount_must_be_positive(client_for, flat, aisha, rohan):
    response = client_for(rohan).post(
        '/api/settlements/', settlement_payload(flat, aisha, amount='-5'), format='json'
    )
    assert response.status_code == 400


def test_outsider_cannot_see_settlements(client_for, flat, aisha, rohan, outsider):
    client_for(rohan).post('/api/settlements/', settlement_payload(flat, aisha), format='json')
    settlement = Settlement.objects.get()

    client = client_for(outsider)
    assert client.get('/api/settlements/').data == []
    assert client.get(f'/api/settlements/{settlement.id}/').status_code == 404
