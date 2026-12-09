"""Small deny-by-default reference. Context/resource must come from trusted server data.

This is not a JWT/OIDC verifier, IAM server or complete laundry permission model.
Authorization must be rechecked in the committing transaction, including policy version.
"""
from dataclasses import dataclass
from strict_input import Rejected, identifier, require_integer


@dataclass(frozen=True)
class Context:
    actor: str
    tenant: str
    sites: frozenset
    permissions: frozenset
    session_version: int
    expires_at: int
    mfa_at: int | None


@dataclass(frozen=True)
class Resource:
    tenant: str
    site: str
    owner: str | None = None


HIGH_RISK = frozenset({"refund.request", "refund.approve", "ledger.adjust",
                       "device.command", "payout.change", "export.personal"})
KNOWN = HIGH_RISK | {"order.read.own", "machine.read", "refund.read"}


def authorize(ctx, action, resource, now, current_session_version):
    if type(action) is not str:
        raise Rejected("DENIED_ACTION")
    require_integer(now)
    require_integer(current_session_version)
    require_integer(ctx.session_version)
    require_integer(ctx.expires_at)
    for item in (ctx.actor, ctx.tenant, resource.tenant, resource.site):
        identifier(item)
    if action not in KNOWN or action not in ctx.permissions:
        raise Rejected("DENIED_ACTION")
    if now >= ctx.expires_at or ctx.session_version != current_session_version:
        raise Rejected("SESSION_REVOKED_OR_EXPIRED")
    if ctx.tenant != resource.tenant or resource.site not in ctx.sites:
        raise Rejected("DENIED_SCOPE")
    if action == "order.read.own" and resource.owner != ctx.actor:
        raise Rejected("DENIED_OWNER")
    if action in HIGH_RISK:
        if ctx.mfa_at is None:
            raise Rejected("STEP_UP_REQUIRED")
        require_integer(ctx.mfa_at)
        if not 0 <= now - ctx.mfa_at <= 300:
            raise Rejected("STEP_UP_REQUIRED")
    return True
