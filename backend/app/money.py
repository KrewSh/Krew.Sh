"""Money display. All amounts are stored as integers in paise (₹1 = 100 paise); database and tool fields
keep their original `*_cents` names, which simply mean "minor currency unit". Shown with Indian digit
grouping, e.g. 15000000 paise -> "₹1,50,000"."""


def inr(paise: int) -> str:
    rupees, p = divmod(abs(int(paise)), 100)
    digits = str(rupees)
    if len(digits) > 3:  # last three digits, then groups of two: 1,50,000
        head, tail = digits[:-3], digits[-3:]
        groups = [head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1]
        digits = ",".join(groups) + "," + tail
    return ("-" if paise < 0 else "") + "₹" + digits + (f".{p:02d}" if p else "")
