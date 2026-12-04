from app.models.identity import StaffRole

ALL = "*"

ROLE_PERMISSIONS: dict[StaffRole, set[str]] = {
    StaffRole.owner: {ALL},
    StaffRole.manager: {
        "branches.read", "members.read", "members.write", "plans.read", "plans.write",
        "subscriptions.write", "attendance.read", "attendance.write", "payments.read", "payments.write",
        "payments.void", "staff.read", "reports.read", "leads.read", "leads.write", "expenses.write",
        "pt.write", "classes.write", "workouts.write", "pos.sell", "pos.manage",
        "branches.checkin_settings", "checkins.review",
    },
    StaffRole.front_desk: {
        "branches.read", "members.read", "members.write", "plans.read", "subscriptions.write",
        "attendance.read", "attendance.write", "payments.write", "leads.read", "leads.write", "pt.write",
        "pos.sell",
    },
    StaffRole.trainer: {"branches.read", "members.read", "attendance.read", "attendance.write", "workouts.write"},
    StaffRole.accountant: {"branches.read", "members.read", "payments.read", "payments.write", "payments.void",
                           "reports.read", "expenses.write", "pos.sell"},
}

# What an owner can switch on or off for one staff member (feature staff_permissions), in plain words.
# Owner-only powers (staff.write, settings.write, activity.read) are never grantable.
GRANTABLE: list[tuple[str, str, str]] = [
    ("Members", "members.read", "See members"),
    ("Members", "members.write", "Add and edit members"),
    ("Members", "subscriptions.write", "Sell, renew, freeze and change memberships"),
    ("Money", "payments.read", "See payments and collections"),
    ("Money", "payments.write", "Take payments"),
    ("Money", "payments.void", "Cancel or refund payments"),
    ("Money", "expenses.write", "Add expenses"),
    ("Money", "reports.read", "See reports, money forecast and insights"),
    ("Check-ins", "attendance.read", "See check-ins"),
    ("Check-ins", "attendance.write", "Check members in at the desk"),
    ("Check-ins", "checkins.review", "Review refused and suspicious check-ins"),
    ("Check-ins", "branches.checkin_settings", "Change check-in location and rules"),
    ("Sales", "leads.read", "See enquiries"),
    ("Sales", "leads.write", "Add and update enquiries"),
    ("Sales", "pos.sell", "Sell in the shop"),
    ("Sales", "pos.manage", "Manage shop products and stock"),
    ("Training", "pt.write", "Sell and log personal training"),
    ("Training", "classes.write", "Run classes and bookings"),
    ("Training", "workouts.write", "Give workout and diet plans"),
    ("Gym", "plans.read", "See membership plans"),
    ("Gym", "plans.write", "Create and edit membership plans"),
    ("Gym", "staff.read", "See the staff list"),
    ("Gym", "branches.read", "See branches"),
]
GRANTABLE_KEYS = {k for _, k, _ in GRANTABLE}


def role_permissions(role: StaffRole) -> set[str]:
    return set(ROLE_PERMISSIONS.get(role, set()))


def has_permission(role: StaffRole, perm: str, grants: list[str] | None = None,
                   revokes: list[str] | None = None) -> bool:
    """Role default, adjusted per staff member when the gym uses custom permissions. Owners keep everything."""
    perms = ROLE_PERMISSIONS.get(role, set())
    if ALL in perms:
        return True
    if revokes and perm in revokes:
        return False
    return perm in perms or bool(grants and perm in grants and perm in GRANTABLE_KEYS)
