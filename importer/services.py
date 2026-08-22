"""Browser-independent HRIS CSV analysis."""

import csv
import io


REQUIRED_FIELDS = frozenset(
    {
        "employee_id",
        "employee_name",
        "email",
        "manager_id",
        "manager_email",
        "department",
    }
)


class UploadError(ValueError):
    """Raised when an uploaded file cannot be analyzed."""


def analyze_csv(file_contents: bytes) -> dict:
    """Parse, validate, and analyze one HRIS CSV upload."""
    rows = _parse_csv_rows(file_contents)
    accepted_employees, validation_errors = _validate_identities(rows)
    roots, relationships, manager_errors = _resolve_managers(accepted_employees)
    validation_errors.extend(manager_errors)

    manager_counts = _count_direct_reports(accepted_employees, relationships)
    cycle_employee_ids = _find_cycle_employee_ids(accepted_employees, relationships)
    cycle_employees = [
        employee
        for employee in accepted_employees
        if employee["employee_id"] in cycle_employee_ids
    ]

    return {
        "total_rows": len(rows),
        "rows": rows,
        "accepted_employees": accepted_employees,
        "validation_errors": validation_errors,
        "root_employees": roots,
        "relationships": relationships,
        "manager_counts": manager_counts,
        "cycle_employees": cycle_employees,
    }


def _parse_csv_rows(file_contents: bytes) -> list[dict]:
    if not isinstance(file_contents, bytes):
        raise UploadError("The uploaded file could not be read.")

    try:
        text = file_contents.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise UploadError("The file must be UTF-8 encoded.") from error

    try:
        reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        raw_headers = reader.fieldnames
    except StopIteration as error:
        raise UploadError("The CSV file is empty or has no header row.") from error
    except csv.Error as error:
        raise UploadError(f"The CSV file is malformed: {error}") from error

    if raw_headers is None:
        raise UploadError("The CSV file is empty or has no header row.")

    headers = [header.strip() for header in raw_headers]
    header_set = set(headers)
    if len(headers) != len(header_set):
        raise UploadError("The CSV header row contains duplicate field names.")
    if header_set != REQUIRED_FIELDS:
        missing = sorted(REQUIRED_FIELDS - header_set)
        unexpected = sorted(header_set - REQUIRED_FIELDS)
        details = []
        if missing:
            details.append("missing: " + ", ".join(missing))
        if unexpected:
            details.append("unexpected: " + ", ".join(unexpected))
        message = "CSV headers must contain exactly the required fields ("
        raise UploadError(message + "; ".join(details) + ").")

    rows = []
    try:
        for source_row, raw_row in enumerate(reader, start=2):
            extra_values = raw_row.get(None, [])
            missing_value_count = sum(value is None for value in raw_row.values())
            value_count = len(headers) - missing_value_count + len(extra_values)
            if value_count != len(headers):
                raise UploadError(
                    f"Source row {source_row} has {value_count} values; expected {len(headers)}."
                )

            row = {
                header: raw_row[raw_header].strip()
                for raw_header, header in zip(raw_headers, headers)
            }
            row["email"] = row["email"].lower()
            row["manager_email"] = row["manager_email"].lower()
            row["source_row"] = source_row
            rows.append(row)
    except csv.Error as error:
        raise UploadError(f"The CSV file is malformed: {error}") from error

    return rows


def _validate_identities(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    employee_id_counts = {}
    email_counts = {}
    for row in rows:
        employee_id = row["employee_id"]
        email = row["email"]
        if employee_id:
            employee_id_counts[employee_id] = employee_id_counts.get(employee_id, 0) + 1
        if email:
            email_counts[email] = email_counts.get(email, 0) + 1

    accepted_employees = []
    validation_errors = []
    for row in rows:
        row_errors = []
        employee_id = row["employee_id"]
        email = row["email"]

        if not employee_id:
            row_errors.append("employee_id is required.")
        elif employee_id_counts[employee_id] > 1:
            row_errors.append("employee_id is duplicated.")

        if not email:
            row_errors.append("email is required.")
        elif email_counts[email] > 1:
            row_errors.append("email is duplicated.")

        row["identity_valid"] = not row_errors
        validation_errors.extend(
            {"source_row": row["source_row"], "message": message}
            for message in row_errors
        )
        if row["identity_valid"]:
            accepted_employees.append(row)

    return accepted_employees, validation_errors


def _resolve_managers(employees: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    employees_by_id = {}
    employees_by_email = {}
    for employee in employees:
        employees_by_id[employee["employee_id"]] = employee
        employees_by_email[employee["email"]] = employee

    roots = []
    relationships = []
    validation_errors = []

    for employee in employees:
        manager_id = employee["manager_id"]
        manager_email = employee["manager_email"]

        if not manager_id and not manager_email:
            roots.append(employee)
            continue

        manager_by_id = employees_by_id.get(manager_id) if manager_id else None
        manager_by_email = employees_by_email.get(manager_email) if manager_email else None

        if manager_id and not manager_by_id:
            validation_errors.append(
                {
                    "source_row": employee["source_row"],
                    "message": f"Manager employee_id '{manager_id}' was not found.",
                }
            )
            continue
        if manager_email and not manager_by_email:
            validation_errors.append(
                {
                    "source_row": employee["source_row"],
                    "message": f"Manager email '{manager_email}' was not found.",
                }
            )
            continue
        if manager_by_id and manager_by_email and manager_by_id is not manager_by_email:
            validation_errors.append(
                {
                    "source_row": employee["source_row"],
                    "message": "manager_id and manager_email refer to different employees.",
                }
            )
            continue

        manager = manager_by_id or manager_by_email
        if manager is employee:
            validation_errors.append(
                {
                    "source_row": employee["source_row"],
                    "message": "An employee cannot manage themselves.",
                }
            )
            continue

        relationships.append({"employee": employee, "manager": manager})

    return roots, relationships, validation_errors


def _count_direct_reports(employees: list[dict], relationships: list[dict]) -> list[dict]:
    direct_report_counts = {}
    for relationship in relationships:
        manager_id = relationship["manager"]["employee_id"]
        direct_report_counts[manager_id] = direct_report_counts.get(manager_id, 0) + 1

    return [
        {
            "manager": employee,
            "direct_report_count": direct_report_counts[employee["employee_id"]],
        }
        for employee in employees
        if employee["employee_id"] in direct_report_counts
    ]


def _find_cycle_employee_ids(employees: list[dict], relationships: list[dict]) -> set[str]:
    manager_by_employee_id = {
        relationship["employee"]["employee_id"]: relationship["manager"]["employee_id"]
        for relationship in relationships
    }
    states = {}  # unset: unvisited, 1: visiting, 2: completed
    cycle_employee_ids = set()

    for employee in employees:
        start_id = employee["employee_id"]
        if states.get(start_id, 0) != 0:
            continue

        path = []
        path_positions = {}
        current_id = start_id
        while current_id and states.get(current_id, 0) == 0:
            states[current_id] = 1
            path_positions[current_id] = len(path)
            path.append(current_id)
            current_id = manager_by_employee_id.get(current_id)

        if current_id and states.get(current_id) == 1:
            cycle_start = path_positions[current_id]
            cycle_employee_ids.update(path[cycle_start:])

        for employee_id in path:
            states[employee_id] = 2

    return cycle_employee_ids
