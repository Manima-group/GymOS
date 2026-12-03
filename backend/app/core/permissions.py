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


def has_permission(role: StaffRole, perm: str) -> bool:
    perms = ROLE_PERMISSIONS.get(role, set())
    return ALL in perms or perm in perms
