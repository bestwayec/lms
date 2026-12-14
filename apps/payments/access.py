"""Payment administration authorization."""

from apps.accounts.access import has_platform_permission, is_platform_admin


def can_manage_payments(user) -> bool:
    """Only active platform administrators may approve or reject payments."""
    return has_platform_permission(user, "payments.change_paymentrequest")


def is_superadmin(user) -> bool:
    """True only for a platform superadmin: Django superuser or role superadmin.

    Used for the operations a plain admin must not do (voucher batch
    generation, voucher revocation). ``is_platform_admin`` is deliberately
    broader, so it is not reused here.
    """
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and (
            getattr(user, "is_superuser", False)
            or getattr(user, "role", None) == "superadmin"
        )
    )


def can_manage_vouchers(user) -> bool:
    """Voucher generation and revocation are superadmin-only operations."""
    return is_superadmin(user) or has_platform_permission(
        user, "payments.add_promovoucher"
    )
