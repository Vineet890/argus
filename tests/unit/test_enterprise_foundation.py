"""Unit & security tests for enterprise IAM, tenancy, KMS, WORM, and job recovery."""

from __future__ import annotations

import base64
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from packages.core.auth import AuthService
from packages.core.contracts import PolicyVersion, Role
from packages.core.enterprise_iam import (
    DualControlPolicyWorkflow,
    IdentityError,
    LoginAnomalyTracker,
    NotConfiguredError,
    OidcConfig,
    OidcIdentityProvider,
    ScimProvisioningService,
    ScimUserPayload,
    TotpMfaService,
    UnconfiguredSamlProvider,
    generate_pkce_pair,
    require_step_up,
    validate_redirect_uri,
    verify_pkce,
)
from packages.core.jobs import JobManager
from packages.core.kms import (
    ExternalKmsProvider,
    KeyAccessError,
    KmsNotConfiguredError,
    LocalDevKeyProvider,
)
from packages.core.tenancy import (
    TenantQuota,
    TenantQuotaExceeded,
    TenantQuotaManager,
    scoped_cache_key,
)
from packages.core.worm_storage import (
    LocalWormTestAdapter,
    S3ObjectLockWormAdapter,
    WormStorageError,
)


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _sign_rs256_jwt(priv_key, kid: str, payload: dict) -> str:
    header = {"alg": "RS256", "typ": "JWT", "kid": kid}
    h = _b64url(json.dumps(header).encode())
    p = _b64url(json.dumps(payload).encode())
    signing_input = f"{h}.{p}".encode("ascii")
    sig = priv_key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{h}.{p}.{_b64url(sig)}"


def test_oidc_jwt_validation_pkce_redirect_and_saml():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_pem = priv.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    cfg = OidcConfig(
        issuer="https://idp.example.com",
        audience="veridict-api",
        allowed_redirect_uris=("https://veridict.example.com/callback",),
        group_role_map={"risk-approvers": Role.APPROVER},
    )
    provider = OidcIdentityProvider(cfg, {"k1": pub_pem})
    now = int(time.time())

    good_jwt = _sign_rs256_jwt(
        priv,
        "k1",
        {
            "sub": "u-123",
            "iss": "https://idp.example.com",
            "aud": "veridict-api",
            "iat": now - 10,
            "exp": now + 300,
            "tenant_id": "t-ent",
            "groups": ["risk-approvers"],
        },
    )
    claims = provider.validate_id_token(good_jwt, now_ts=now)
    assert claims.mapped_role == Role.APPROVER
    assert claims.tenant_id == "t-ent"

    # Expired, wrong issuer, wrong audience, bad kid all fail closed.
    expired = _sign_rs256_jwt(priv, "k1", {"sub": "u", "iss": "https://idp.example.com", "aud": "veridict-api", "iat": now - 600, "exp": now - 120})
    with pytest.raises(IdentityError, match="expired"):
        provider.validate_id_token(expired, now_ts=now)
    wrong_iss = _sign_rs256_jwt(priv, "k1", {"sub": "u", "iss": "https://evil.example", "aud": "veridict-api", "iat": now, "exp": now + 300})
    with pytest.raises(IdentityError, match="issuer"):
        provider.validate_id_token(wrong_iss, now_ts=now)
    wrong_aud = _sign_rs256_jwt(priv, "k1", {"sub": "u", "iss": "https://idp.example.com", "aud": "other-app", "iat": now, "exp": now + 300})
    with pytest.raises(IdentityError, match="audience"):
        provider.validate_id_token(wrong_aud, now_ts=now)
    bad_kid = _sign_rs256_jwt(priv, "unknown", {"sub": "u", "iss": "https://idp.example.com", "aud": "veridict-api", "iat": now, "exp": now + 300})
    with pytest.raises(IdentityError, match="kid"):
        provider.validate_id_token(bad_kid, now_ts=now)

    # PKCE & redirect URI allowlist.
    verifier, challenge = generate_pkce_pair()
    assert verify_pkce(verifier, challenge) is True
    assert verify_pkce("wrong", challenge) is False
    assert validate_redirect_uri("https://veridict.example.com/callback", cfg.allowed_redirect_uris)
    with pytest.raises(IdentityError):
        validate_redirect_uri("https://evil.example/cb", cfg.allowed_redirect_uris)

    with pytest.raises(NotConfiguredError):
        UnconfiguredSamlProvider().validate_assertion("fake")


def test_totp_mfa_step_up_lockout_dual_control_and_scim():
    mfa = TotpMfaService()
    secret = mfa.generate_secret()
    now = 1_800_000_000.0
    code = mfa.current_code(secret, now_ts=now)
    assert mfa.verify_code("u1", secret, code, now_ts=now) is True
    # Replay of the same TOTP step must be rejected.
    assert mfa.verify_code("u1", secret, code, now_ts=now) is False

    require_step_up(time.time())
    with pytest.raises(IdentityError):
        require_step_up(time.time() - 600)

    tracker = LoginAnomalyTracker(max_failures=2, lockout_seconds=60)
    tracker.record_failure("alice")
    assert tracker.record_failure("alice") is True
    with pytest.raises(IdentityError, match="locked"):
        tracker.check_allowed("alice")
    tracker.record_success("alice")
    tracker.check_allowed("alice")

    # Dual-control policy modification.
    dc = DualControlPolicyWorkflow()
    req = dc.propose("admin-1", PolicyVersion(version="p-v2"), "Tighten threshold")
    with pytest.raises(IdentityError, match="Dual control"):
        dc.decide(req.request_id, "admin-1", approve=True, decision_reason="self")
    approved = dc.decide(req.request_id, "admin-2", approve=True, decision_reason="reviewed")
    assert approved.status == "APPROVED"

    # SCIM provisioning & immediate session revocation on deprovisioning.
    auth = AuthService()
    scim = ScimProvisioningService(auth)
    info = scim.provision(ScimUserPayload(userName="sso-user", tenantId="t1", role=Role.ANALYST))
    assert info["active"] is True
    tok, _ = auth.authenticate("sso-user", "wrong") or (None, None)
    assert tok is None
    with auth._lock:
        u = auth._users_by_name["sso-user"]
    from packages.core.auth import SessionRecord
    auth._sessions["h1"] = SessionRecord(token_hash="h1", actor=u.to_actor(), csrf_token="c", expires_at=time.time() + 60)
    deprov = scim.deprovision("sso-user")
    assert deprov["revoked_sessions"] == 1


def test_tenant_quotas_and_scoped_cache_keys():
    qm = TenantQuotaManager(TenantQuota(tenant_id="default", requests_per_minute=2, max_investigations_per_day=1, max_concurrent_jobs=1, max_positions_per_portfolio=2))
    qm.check_request("t1")
    qm.check_request("t1")
    with pytest.raises(TenantQuotaExceeded):
        qm.check_request("t1")
    # Tenant t2 is unaffected by t1's exhaustion.
    qm.check_request("t2")

    with pytest.raises(TenantQuotaExceeded):
        qm.consume_investigation("t1", position_count=3)
    qm.consume_investigation("t1", position_count=1)
    with pytest.raises(TenantQuotaExceeded):
        qm.consume_investigation("t1", position_count=1)

    qm.acquire_job_slot("t1")
    with pytest.raises(TenantQuotaExceeded):
        qm.acquire_job_slot("t1")
    qm.release_job_slot("t1")
    qm.acquire_job_slot("t1")

    assert scoped_cache_key("t1", "ev", "abc") != scoped_cache_key("t2", "ev", "abc")


def test_kms_ed25519_rotation_revocation_envelope_and_external_fail_closed():
    kms = LocalDevKeyProvider("k1")
    assert kms.is_hsm_backed is False
    msg = b"checkpoint|1|abc"
    sig1 = kms.sign_ed25519("k1", msg)
    assert kms.verify_ed25519("k1", msg, sig1) is True

    kms.rotate_key("k2")
    # Old RETIRED key still verifies historical checkpoints, cannot sign new ones.
    assert kms.verify_ed25519("k1", msg, sig1) is True
    with pytest.raises(KeyAccessError):
        kms.sign_ed25519("k1", msg)

    kms.revoke_key("k1")
    assert kms.verify_ed25519("k1", msg, sig1) is False

    # Envelope encryption round-trip & AAD binding.
    env = kms.encrypt_envelope(b"sensitive-payload", aad=b"tenant-a")
    assert kms.decrypt_envelope(env, aad=b"tenant-a") == b"sensitive-payload"
    from cryptography.exceptions import InvalidTag

    with pytest.raises(InvalidTag):
        kms.decrypt_envelope(env, aad=b"tenant-b")

    ext = ExternalKmsProvider()
    with pytest.raises(KmsNotConfiguredError):
        ext.sign_ed25519("k", b"m")


def test_worm_local_adapter_and_s3_fail_closed(tmp_path: Path):
    worm = LocalWormTestAdapter(tmp_path / "worm")
    worm.put_checkpoint(sequence=1, checkpoint_id="c1", payload={"hash": "h1"})
    worm.put_checkpoint(sequence=3, checkpoint_id="c3", payload={"hash": "h3"})

    with pytest.raises(WormStorageError, match="already exists"):
        worm.put_checkpoint(sequence=1, checkpoint_id="c1", payload={"hash": "tampered"})
    assert worm.detect_sequence_gaps() == [2]

    with pytest.raises(WormStorageError, match="not configured"):
        S3ObjectLockWormAdapter().put_checkpoint(sequence=1, checkpoint_id="c", payload={})


def test_job_manager_leases_fencing_reclaim_and_dead_letter():
    auth = AuthService()
    analyst = auth.create_user(username="a", password="Password!1", role=Role.ANALYST, tenant_id="t1").to_actor()
    mgr = JobManager(lease_seconds=10)
    try:
        # Insert a simulated crashed RUNNING job with an expired lease.
        past = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()
        mgr._jobs["j-crash-1"] = {
            "job_id": "j-crash-1",
            "idempotency_key": "t1:job:c1",
            "owner_id": analyst.actor_id,
            "tenant_id": "t1",
            "status": "RUNNING",
            "attempts": 1,
            "max_attempts": 2,
            "fencing_token": 5,
            "lease_expires_at": past,
            "status_history_json": [],
        }
        mgr._jobs["j-crash-2"] = {
            "job_id": "j-crash-2",
            "idempotency_key": "t1:job:c2",
            "owner_id": analyst.actor_id,
            "tenant_id": "t1",
            "status": "RUNNING",
            "attempts": 2,
            "max_attempts": 2,
            "fencing_token": 7,
            "lease_expires_at": past,
            "status_history_json": [],
        }
        # Stale worker fencing token is rejected.
        assert mgr.heartbeat("j-crash-1", fencing_token=4) is False
        assert mgr.heartbeat("j-crash-1", fencing_token=5) is True

        # Expire again and reclaim.
        mgr._jobs["j-crash-1"]["lease_expires_at"] = past
        reclaimed = mgr.reclaim_stale_jobs()
        assert set(reclaimed) == {"j-crash-1", "j-crash-2"}
        assert mgr._jobs["j-crash-1"]["status"] == "QUEUED"
        assert mgr._jobs["j-crash-2"]["status"] == "REQUIRES_RECOVERY"
    finally:
        mgr.shutdown()
