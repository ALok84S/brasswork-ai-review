
import calendar
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def calculate_age(dob, as_of):
    """Calculate age on the assignment's reference date."""
    try:
        birth = date.fromisoformat(str(dob))
        age = as_of.year - birth.year
        if (as_of.month, as_of.day) < (birth.month, birth.day):
            age -= 1
        return age
    except (ValueError, TypeError):
        return None


def subtract_one_year(d):
    """Subtract one calendar year safely."""
    try:
        return d.replace(year=d.year - 1)
    except ValueError:
        return d.replace(year=d.year - 1, day=28)


def check_induction(application, area, as_of):
    """Check whether the required induction is valid."""
    induction_name = area.get("induction")

    for record in application.get("inductions") or []:
        if not isinstance(record, dict):
            continue

        if record.get("induction") != induction_name:
            continue

        try:
            completed = date.fromisoformat(
                str(record["completed_on"])
            )
        except (ValueError, KeyError, TypeError):
            continue

        if completed <= as_of and completed >= subtract_one_year(as_of):
            return "pass", "Valid induction already on record"

    return "fail", f"Valid {induction_name} induction not found"


def check_age_and_guardian(application, area, as_of):
    """Check minimum age and guardian requirements."""
    applicant = application.get("applicant") or {}
    age = calculate_age(applicant.get("date_of_birth"), as_of)

    if age is None:
        return "unclear", "Date of birth is missing or invalid"

    minimum = area.get("min_age", 0)

    if age < minimum:
        return "fail", f"Applicant is {age}; minimum age is {minimum}"

    guardian_below = area.get("guardian_below")

    if guardian_below is not None and age < guardian_below:
        guardian = application.get("guardian")

        if not isinstance(guardian, dict) or not str(
            guardian.get("name", "")
        ).strip():
            return "fail", (
                f"Named guardian required for applicants under "
                f"{guardian_below}"
            )

    return "pass", f"Age requirement satisfied ({age} years)"


def to_utc(day, clock, tz):
    """Convert a local date/time to UTC."""
    local_dt = datetime.combine(day, clock).replace(tzinfo=tz)
    return local_dt.astimezone(timezone.utc)



def check_availability(application, area, as_of, slot_timezone):
    """Compare weekly availability in UTC, including weekday shifts."""
    availability = application.get("availability")
    if not isinstance(availability, dict):
        return "unclear", "Availability data is missing or invalid"

    tz_name = availability.get("timezone")

    if not tz_name:
        return "unclear", "Applicant timezone is missing"

    try:
        applicant_tz = ZoneInfo(tz_name)
        area_tz = ZoneInfo(slot_timezone)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return "unclear", "Invalid or unknown timezone"

    windows = availability.get("windows")
    if not isinstance(windows, list) or not windows:
        return "unclear", "No availability windows provided"

    slots = area.get("open_slots") or []

    weekdays = {
        name: index for index, name in enumerate(calendar.day_abbr)
    }

    applicant_intervals = []
    area_intervals = []

    # Build recurring weekly intervals in each local timezone.
    for offset in range(15):
        day = as_of + timedelta(days=offset)

        for window in windows:
            if not isinstance(window, dict):
                continue
            window_day = window.get("day")
            if (
                not isinstance(window_day, str)
                or weekdays.get(window_day) != day.weekday()
            ):
                continue

            try:
                start = time.fromisoformat(window["from"])
                end = time.fromisoformat(window["to"])
                if end <= start:
                    continue

                applicant_intervals.append((
                    to_utc(day, start, applicant_tz),
                    to_utc(day, end, applicant_tz)
                ))
            except (ValueError, KeyError, TypeError):
                continue

        for slot in slots:
            try:
                slot_day, slot_from, slot_to = slot
                if (
                    not isinstance(slot_day, str)
                    or weekdays.get(slot_day) != day.weekday()
                ):
                    continue

                start = time.fromisoformat(slot_from)
                end = time.fromisoformat(slot_to)
                if end <= start:
                    continue

                area_intervals.append((
                    to_utc(day, start, area_tz),
                    to_utc(day, end, area_tz)
                ))
            except (ValueError, TypeError):
                continue

    for applicant_start, applicant_end in applicant_intervals:
        for area_start, area_end in area_intervals:
            overlap_start = max(applicant_start, area_start)
            overlap_end = min(applicant_end, area_end)

            minutes = (
                overlap_end - overlap_start
            ).total_seconds() / 60

            if minutes >= 60:
                return "pass", f"Overlap of {minutes:.0f} minutes"

    return "fail", "No availability overlap of at least 60 minutes"



def run_rule_checks(application, areas_data):
    """Run all applicable checks for every requested area."""
    results = []

    as_of = date.fromisoformat(areas_data["as_of"])
    slot_timezone = areas_data["slot_timezone"]

    areas = {
        area["area_id"]: area
        for area in areas_data.get("areas", [])
    }

    for area_id in application.get("requested_areas", []):
        area = areas.get(area_id)

        if area is None:
            results.append({
                "application_id": application["application_id"],
                "area_id": area_id,
                "check": "area_open",
                "result": "unclear",
                "detail": "Unknown area ID"
            })
            continue

        status = area.get("status")

        if status != "open":
            results.append({
                "application_id": application["application_id"],
                "area_id": area_id,
                "check": "area_open",
                "result": "fail" if status == "closed" else "unclear",
                "detail": (
                    area.get("note", "Area is not accepting new applicants")
                    if status == "closed"
                    else "Area status is missing or unknown"
                )
            })
            continue

        results.append({
            "application_id": application["application_id"],
            "area_id": area_id,
            "check": "area_open",
            "result": "pass",
            "detail": "Area is open"
        })

        age_result, age_detail = check_age_and_guardian(
            application, area, as_of
        )

        results.append({
            "application_id": application["application_id"],
            "area_id": area_id,
            "check": "age",
            "result": age_result,
            "detail": age_detail
        })

        induction_result, induction_detail = check_induction(
            application, area, as_of
        )

        results.append({
            "application_id": application["application_id"],
            "area_id": area_id,
            "check": "induction",
            "result": induction_result,
            "detail": induction_detail
        })

        availability_result, availability_detail = check_availability(
            application, area, as_of, slot_timezone
        )

        results.append({
            "application_id": application["application_id"],
            "area_id": area_id,
            "check": "availability",
            "result": availability_result,
            "detail": availability_detail
        })

    return results
