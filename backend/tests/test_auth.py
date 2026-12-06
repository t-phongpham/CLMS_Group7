"""Guardian authentication, token round-trip, and device authorization."""

import pytest

from app.auth.security import create_access_token, decode_access_token, hash_password, verify_password
from app.auth.service import DeviceAccessDeniedError, InvalidCredentialsError
from scripts.seed_data import DEMO_DEVICE_ID, DEMO_GUARDIAN_EMAIL, DEMO_GUARDIAN_PASSWORD


def test_hash_password_round_trips_and_rejects_wrong_password():
    digest = hash_password("Demo1234!")
    assert verify_password("Demo1234!", digest)
    assert not verify_password("wrong-password", digest)


def test_access_token_round_trips_guardian_id(backend):
    token = create_access_token("guardian-1", backend.settings)
    assert decode_access_token(token, backend.settings) == "guardian-1"


def test_authenticate_accepts_seeded_guardian_and_rejects_bad_password(backend):
    guardian = backend.services.guardians.authenticate(DEMO_GUARDIAN_EMAIL, DEMO_GUARDIAN_PASSWORD)
    assert guardian.email == DEMO_GUARDIAN_EMAIL
    with pytest.raises(InvalidCredentialsError):
        backend.services.guardians.authenticate(DEMO_GUARDIAN_EMAIL, "wrong-password")
    with pytest.raises(InvalidCredentialsError):
        backend.services.guardians.authenticate("nobody@example.com", DEMO_GUARDIAN_PASSWORD)


def test_authorize_device_allows_linked_and_denies_unlinked(backend):
    guardian = backend.services.guardians.authenticate(DEMO_GUARDIAN_EMAIL, DEMO_GUARDIAN_PASSWORD)
    backend.services.guardians.authorize_device(guardian.id, DEMO_DEVICE_ID)
    with pytest.raises(DeviceAccessDeniedError):
        backend.services.guardians.authorize_device(guardian.id, "unknown-device")


def test_list_devices_returns_only_linked_devices(backend):
    guardian = backend.services.guardians.authenticate(DEMO_GUARDIAN_EMAIL, DEMO_GUARDIAN_PASSWORD)
    devices = backend.services.guardians.list_devices(guardian.id)
    assert [device.id for device in devices] == [DEMO_DEVICE_ID]
