import json
import secrets

from webauthn import (
    base64url_to_bytes,
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.application import errors

UV = UserVerificationRequirement.REQUIRED


def registration_options(config, subject, name, known):
    opts = generate_registration_options(
        rp_id=config.rp_id,
        challenge=secrets.token_bytes(32),
        rp_name="Clinic Flow",
        user_id=base64url_to_bytes(subject),
        user_name=name or "Сотрудник",
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED, require_resident_key=True, user_verification=UV
        ),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(k)) for k in known],
    )
    return json.loads(options_to_json(opts))


def authentication_options(config):
    opts = generate_authentication_options(rp_id=config.rp_id, challenge=secrets.token_bytes(32), user_verification=UV)
    return json.loads(options_to_json(opts))


def expected(config, data):
    return dict(
        credential=data.credential,
        expected_challenge=base64url_to_bytes(data.challenge),
        expected_origin=config.origin,
        expected_rp_id=config.rp_id,
        require_user_verification=True,
    )


def registration(config, data):
    try:
        proof = verify_registration_response(**expected(config, data))
        return (
            bytes_to_base64url(proof.credential_id),
            bytes_to_base64url(proof.credential_public_key),
            proof.sign_count,
            len(proof.credential_id),
        )
    except (WebAuthnException, ValueError, TypeError, KeyError, AttributeError, IndexError):
        raise errors.UnauthorizedError from None


def authenticate(config, data, subject, key):
    try:
        if data.credential["response"]["userHandle"] != subject:
            raise errors.UnauthorizedError()
        proof = verify_authentication_response(
            **expected(config, data),
            credential_public_key=base64url_to_bytes(key.public_key),
            credential_current_sign_count=key.counter,
        )
    except (WebAuthnException, ValueError, TypeError, KeyError, AttributeError, IndexError):
        raise errors.UnauthorizedError() from None
    return proof.new_sign_count
