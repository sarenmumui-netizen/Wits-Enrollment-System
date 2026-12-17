"""Fixed example distribution used by migration 0011 and the local seed command."""
from decimal import Decimal

FEES = (
    ("Tuition Fee", "Course instruction", Decimal("36000.00")),
    ("Miscellaneous Fee", "Student services and library", Decimal("6796.89")),
    ("Other Charges", "Registration and records", Decimal("1000.00")),
    ("Laboratory Fees", "Engineering laboratory access", Decimal("13000.00")),
)
STAFF = (
    "Maria Elena Villareal", "Joshua Miguel Flores", "Angela Mae Soriano",
    "Rafael Dominic Mendoza", "Christine Anne Navarro",
)
STAGES = ("Prelim", "Midterm", "Semi-Final", "Final")


def payment_description(index, part):
    stage = STAGES[index]
    if index == 0 and part == 2:
        return "Prelim Payment", "Prelim installment remainder", STAFF[0]
    if part == 2:
        return "Online Payment", f"{stage} installment remainder", STAFF[4]
    if index == 0:
        return "Enrollment Payment", "Applied to prelim installment", STAFF[0]
    return f"{stage} Payment", "First installment portion", STAFF[index]
