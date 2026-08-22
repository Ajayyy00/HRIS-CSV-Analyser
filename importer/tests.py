from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase

from .services import analyze_csv


class CsvAnalysisTests(SimpleTestCase):
    csv_headers = "employee_id,employee_name,email,manager_id,manager_email,department\n"

    def test_headers_can_be_in_a_different_order(self):
        content = (
            "department,email,manager_email,employee_name,employee_id,manager_id\n"
            "Engineering,person@example.com,,A Person,E-1,\n"
        ).encode()

        result = analyze_csv(content)

        self.assertEqual(result["rows"][0]["employee_id"], "E-1")
        self.assertEqual(result["rows"][0]["department"], "Engineering")

    def test_quoted_values_can_contain_commas(self):
        result = analyze_csv(
            (self.csv_headers + 'E-1,"Smith, Jane",jane@example.com,,,"People, Operations"\n').encode()
        )

        self.assertEqual(result["rows"][0]["employee_name"], "Smith, Jane")
        self.assertEqual(result["rows"][0]["department"], "People, Operations")

    def test_utf8_bom_is_supported(self):
        result = analyze_csv(
            (self.csv_headers + "E-1,Jane,jane@example.com,,,Engineering\n").encode("utf-8-sig")
        )

        self.assertEqual(result["rows"][0]["employee_id"], "E-1")

    def test_missing_headers_are_shown_as_a_page_error(self):
        response = Client().post(
            "/",
            {"csv_file": SimpleUploadedFile("employees.csv", b"employee_id,email\nE-1,person@example.com\n")},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "CSV headers must contain exactly the required fields")

    def test_whitespace_is_trimmed_and_emails_are_normalized(self):
        result = analyze_csv(
            (self.csv_headers + " E-1 , Jane , JANE@EXAMPLE.COM , M-1 , MANAGER@EXAMPLE.COM , Engineering \n").encode()
        )

        row = result["rows"][0]
        self.assertEqual(row["employee_id"], "E-1")
        self.assertEqual(row["employee_name"], "Jane")
        self.assertEqual(row["email"], "jane@example.com")
        self.assertEqual(row["manager_email"], "manager@example.com")

    def test_source_row_numbers_are_one_based_and_include_the_header(self):
        result = analyze_csv(
            (self.csv_headers + "E-1,Jane,jane@example.com,,,Engineering\nE-2,Sam,sam@example.com,,,Sales\n").encode()
        )

        self.assertEqual(result["total_rows"], 2)
        self.assertEqual([row["source_row"] for row in result["rows"]], [2, 3])

    def test_missing_identity_fields_are_invalid(self):
        result = analyze_csv(
            (self.csv_headers + ",Jane,jane@example.com,,,Engineering\nE-1,Sam,,,,Sales\n").encode()
        )

        self.assertEqual(result["accepted_employees"], [])
        self.assertEqual(
            result["validation_errors"],
            [
                {"source_row": 2, "message": "employee_id is required."},
                {"source_row": 3, "message": "email is required."},
            ],
        )

    def test_duplicate_employee_id_invalidates_every_affected_row(self):
        result = analyze_csv(
            (self.csv_headers + "E-1,Jane,jane@example.com,,,Engineering\nE-1,Sam,sam@example.com,,,Sales\n").encode()
        )

        self.assertEqual(result["accepted_employees"], [])
        self.assertEqual(
            result["validation_errors"],
            [
                {"source_row": 2, "message": "employee_id is duplicated."},
                {"source_row": 3, "message": "employee_id is duplicated."},
            ],
        )

    def test_duplicate_email_invalidates_every_affected_row(self):
        result = analyze_csv(
            (self.csv_headers + "E-1,Jane,person@example.com,,,Engineering\nE-2,Sam,PERSON@example.com,,,Sales\n").encode()
        )

        self.assertEqual(result["accepted_employees"], [])
        self.assertEqual(
            result["validation_errors"],
            [
                {"source_row": 2, "message": "email is duplicated."},
                {"source_row": 3, "message": "email is duplicated."},
            ],
        )

    def test_manager_can_be_found_by_id(self):
        result = analyze_csv(
            (
                self.csv_headers
                + "M-1,Manager,manager@example.com,,,Engineering\n"
                + "E-1,Employee,employee@example.com,M-1,,Engineering\n"
            ).encode()
        )

        relationship = result["relationships"][0]
        self.assertEqual(relationship["employee"]["employee_id"], "E-1")
        self.assertEqual(relationship["manager"]["employee_id"], "M-1")

    def test_manager_can_be_found_by_email(self):
        result = analyze_csv(
            (
                self.csv_headers
                + "M-1,Manager,manager@example.com,,,Engineering\n"
                + "E-1,Employee,employee@example.com,,MANAGER@EXAMPLE.COM,Engineering\n"
            ).encode()
        )

        self.assertEqual(result["relationships"][0]["manager"]["email"], "manager@example.com")

    def test_both_manager_references_can_point_to_the_same_employee(self):
        result = analyze_csv(
            (
                self.csv_headers
                + "M-1,Manager,manager@example.com,,,Engineering\n"
                + "E-1,Employee,employee@example.com,M-1,manager@example.com,Engineering\n"
            ).encode()
        )

        self.assertEqual(len(result["relationships"]), 1)
        self.assertEqual(result["validation_errors"], [])

    def test_conflicting_manager_references_are_invalid(self):
        result = analyze_csv(
            (
                self.csv_headers
                + "M-1,First Manager,first@example.com,,,Engineering\n"
                + "M-2,Second Manager,second@example.com,,,Engineering\n"
                + "E-1,Employee,employee@example.com,M-1,second@example.com,Engineering\n"
            ).encode()
        )

        self.assertEqual(result["relationships"], [])
        self.assertEqual(result["validation_errors"][-1]["source_row"], 4)
        self.assertIn("different employees", result["validation_errors"][-1]["message"])

    def test_missing_manager_creates_an_error_without_rejecting_employee(self):
        result = analyze_csv(
            (self.csv_headers + "E-1,Employee,employee@example.com,MISSING,,Engineering\n").encode()
        )

        self.assertEqual(len(result["accepted_employees"]), 1)
        self.assertEqual(result["relationships"], [])
        self.assertEqual(result["root_employees"], [])
        self.assertEqual(result["validation_errors"][-1]["source_row"], 2)
        self.assertIn("was not found", result["validation_errors"][-1]["message"])

    def test_self_manager_creates_an_error(self):
        result = analyze_csv(
            (self.csv_headers + "E-1,Employee,employee@example.com,E-1,,Engineering\n").encode()
        )

        self.assertEqual(result["relationships"], [])
        self.assertEqual(result["root_employees"], [])
        self.assertEqual(result["validation_errors"][-1]["message"], "An employee cannot manage themselves.")

    def test_blank_manager_fields_create_a_root(self):
        result = analyze_csv(
            (self.csv_headers + "E-1,Employee,employee@example.com,,,Engineering\n").encode()
        )

        self.assertEqual([row["employee_id"] for row in result["root_employees"]], ["E-1"])
        self.assertEqual(result["relationships"], [])

    def test_manager_with_multiple_direct_reports_is_counted(self):
        result = analyze_csv(
            (
                self.csv_headers
                + "M-1,Manager,manager@example.com,,,Engineering\n"
                + "E-1,One,one@example.com,M-1,,Engineering\n"
                + "E-2,Two,two@example.com,M-1,,Engineering\n"
            ).encode()
        )

        self.assertEqual(
            result["manager_counts"],
            [{"manager": result["rows"][0], "direct_report_count": 2}],
        )

    def test_indirect_reports_are_not_counted_as_direct_reports(self):
        result = analyze_csv(
            (
                self.csv_headers
                + "A,A,a@example.com,,,Engineering\n"
                + "B,B,b@example.com,A,,Engineering\n"
                + "C,C,c@example.com,B,,Engineering\n"
            ).encode()
        )

        counts = {item["manager"]["employee_id"]: item["direct_report_count"] for item in result["manager_counts"]}
        self.assertEqual(counts, {"A": 1, "B": 1})

    def test_simple_three_person_cycle_is_detected(self):
        result = analyze_csv(
            (
                self.csv_headers
                + "A,A,a@example.com,B,,Engineering\n"
                + "B,B,b@example.com,C,,Engineering\n"
                + "C,C,c@example.com,A,,Engineering\n"
            ).encode()
        )

        self.assertEqual([row["employee_id"] for row in result["cycle_employees"]], ["A", "B", "C"])

    def test_chain_leading_into_cycle_does_not_mark_outside_employee_cyclic(self):
        result = analyze_csv(
            (
                self.csv_headers
                + "D,D,d@example.com,A,,Engineering\n"
                + "A,A,a@example.com,B,,Engineering\n"
                + "B,B,b@example.com,C,,Engineering\n"
                + "C,C,c@example.com,A,,Engineering\n"
            ).encode()
        )

        self.assertEqual([row["employee_id"] for row in result["cycle_employees"]], ["A", "B", "C"])

    def test_graph_without_cycles_has_no_cycle_employees(self):
        result = analyze_csv(
            (
                self.csv_headers
                + "A,A,a@example.com,,,Engineering\n"
                + "B,B,b@example.com,A,,Engineering\n"
                + "C,C,c@example.com,B,,Engineering\n"
            ).encode()
        )

        self.assertEqual(result["cycle_employees"], [])
