# VERIDICT — Enterprise Identity Architecture

## Dual-Mode Design (Zero Local IdP Dependency)
- **Local / Dev / Test**: Uses `AuthService` with Argon2id (`argon2-cffi==25.1.0`), durable Postgres `auth_sessions` (SHA-256 `token_hash` only), idle (`1800s`) + absolute (`28800s`) + concurrent (`5`) limits, fixation rotation, generic errors + dummy timing equalization, cookie CSRF (including logout), and `LoginAnomalyTracker`. No default admin account exists.
- **Enterprise Interfaces (`packages/core/enterprise_iam.py`)**:
  - `OidcIdentityProvider`: RS256/ES256 ID token validation (issuer, audience, expiry, `iat`, `kid`), PKCE S256 (`generate_pkce_pair` / `verify_pkce`), exact `redirect_uri` allowlisting, and group → VERIDICT `Role` mapping.
  - `SamlProvider` (`UnconfiguredSamlProvider`): clean fail-closed interface until an enterprise XML-DSig IdP library is integrated.
  - `TotpMfaService`: RFC 6238 TOTP (constant-time compare, step replay defense) + `require_step_up()` guard for privileged admin actions.
  - `DualControlPolicyWorkflow`: proposer ≠ approver policy version promotion (`policy_change_requests` table in `0006_enterprise_foundation.sql`).
  - `ScimProvisioningService`: user provisioning (CSPRNG password) and immediate session-revoking deprovisioning.

## External Actions Required for Production SSO
- Configure live enterprise OIDC/SAML tenant credentials and JWKS endpoint.
- Require MFA + step-up authentication for all `ADMIN` and `APPROVER` accounts.
