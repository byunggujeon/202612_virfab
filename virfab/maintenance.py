"""Run-local preventive maintenance. Non-MET values are simulation presets."""

# Group, wafer visits between services, simulated minutes including qualification.
PROFILES = [
    ("IN SRT BS OUT RCV", 1000, 15),
    ("OVL RS FILM CD DF BIM MON", 750, 20),
    ("ETEST", 500, 30),
    ("TRK BTK EXP BEX", 500, 40),
    ("FW CLN", 400, 30),
    ("OX GOX RTA FGA", 500, 60),
    ("LPC POLY ILD PVD PSV", 250, 60),
    ("DIE SIE GTE ASH CT PC BAS PAD BMT", 200, 45),
    ("IMP", 300, 60),
    ("CMP", 150, 30),
    ("MET", 127, 45),
]
DEFAULTS = {g: (limit, minutes) for groups, limit, minutes in PROFILES for g in groups.split()}


def settings(group):
    limit, minutes = DEFAULTS.get(group, (250, 45))
    return {"limit_wafers": limit, "duration_min": minutes}


def maximum(group):
    # F08/P2 metal etch is only defined up to age 126 at wafer start.
    return 127 if group == "MET" else 10000


def default_auto_pm(group):
    return {"enabled": True, "actor": "SYSTEM", "ms": 0, **settings(group)}
