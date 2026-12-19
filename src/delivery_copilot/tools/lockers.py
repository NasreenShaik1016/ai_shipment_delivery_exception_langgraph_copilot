SIZE_LEVEL = {"SMALL": 1, "MEDIUM": 2, "LARGE": 3}


def check_locker_availability(lockers: list[dict], package_size: str) -> list[dict]:
    """Annotate each locker with `eligible` and a human-readable `reason`.

    Rules (same as the notebook):
      1. The package must fit the locker's max size.
      2. A FULL locker is never eligible.
      3. A LIMITED locker only accepts SMALL packages.
    Unknown package or locker sizes are ineligible instead of silently fitting.
    """
    package_size = (package_size or "").upper().strip()
    pkg_level = SIZE_LEVEL.get(package_size)
    results: list[dict] = []

    for original in lockers:
        locker = dict(original)
        locker_max = SIZE_LEVEL.get(str(locker.get("max_package_size", "")).upper())
        status = str(locker.get("capacity_status", "")).upper()

        if pkg_level is None or locker_max is None:
            locker["eligible"], locker["reason"] = False, "Unknown package or locker size"
        elif locker_max < pkg_level:
            locker["eligible"] = False
            locker["reason"] = f"Locker max {locker['max_package_size']} < package {package_size}"
        elif status == "FULL":
            locker["eligible"], locker["reason"] = False, "Locker is FULL"
        elif status == "LIMITED" and package_size != "SMALL":
            locker["eligible"] = False
            locker["reason"] = "Locker is LIMITED - only SMALL packages accepted"
        else:
            locker["eligible"], locker["reason"] = True, "Compatible"

        results.append(locker)
    return results