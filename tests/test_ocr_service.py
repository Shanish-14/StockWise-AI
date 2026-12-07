import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.api.ocr_service import extract_batch_number, scan_product_image
from src.expiry.date_detector import extract_dates, parse_product_date


def ocr_box(text, x=0, y=0, confidence=0.95):
    width = max(20, len(text) * 9)
    return (
        [
            [x, y],
            [x + width, y],
            [x + width, y + 20],
            [x, y + 20],
        ],
        text,
        confidence,
    )


class ExpiryDateDetectorTests(unittest.TestCase):
    def scan(self, ocr_results):
        with tempfile.TemporaryDirectory() as directory:
            image_path = Path(directory) / "fixture.jpg"
            image_path.write_bytes(b"mocked image")
            reader = Mock()
            reader.readtext.return_value = ocr_results
            with patch("src.api.ocr_service.get_reader", return_value=reader):
                return scan_product_image(str(image_path))

    def test_expiry_date_only_is_suggested(self):
        result = self.scan([ocr_box("BEST BEFORE 15/12/2026")])

        self.assertEqual(result["suggested_expiry_date"], "2026-12-15")
        self.assertEqual(result["detected_dates"][0]["label_type"], "expiry")

    def test_manufacturing_and_expiry_dates_select_expiry(self):
        result = self.scan([
            ocr_box("MFG", x=0),
            ocr_box("01/01/2026", x=40),
            ocr_box("EXP", x=150),
            ocr_box("15/12/2026", x=190),
        ])

        self.assertEqual(result["suggested_expiry_date"], "2026-12-15")
        labels = {
            entry["expiry_date"]: entry["label_type"]
            for entry in result["detected_dates"]
        }
        self.assertEqual(labels["2026-01-01"], "manufacturing")
        self.assertEqual(labels["2026-12-15"], "expiry")

    def test_manufacturing_date_only_has_no_expiry_suggestion(self):
        result = self.scan([ocr_box("MFG DATE 01/01/2026")])

        self.assertIsNone(result["suggested_expiry_date"])
        self.assertEqual(result["detected_dates"][0]["label_type"], "manufacturing")

    def test_no_dates_returns_null_suggestions(self):
        result = self.scan([ocr_box("FRESH PRODUCT STOCK AVAILABLE")])

        self.assertTrue(result["success"])
        self.assertEqual(result["detected_dates"], [])
        self.assertIsNone(result["suggested_expiry_date"])
        self.assertIsNone(result["suggested_batch_number"])

    def test_unlabeled_date_is_not_guessed_as_expiry(self):
        for value in ("15/12/2026", "15 Dec 2026"):
            with self.subTest(value=value):
                result = self.scan([ocr_box(value)])

                self.assertIsNone(result["suggested_expiry_date"])
                self.assertEqual(result["detected_dates"][0]["label_type"], "unknown")

    def test_invalid_calendar_date_is_rejected(self):
        for value in (
            "31/02/2026",
            "2026-02-29",
            "31 February 2026",
            "February 30, 2026",
        ):
            with self.subTest(value=value):
                self.assertIsNone(parse_product_date(value))
                self.assertEqual(extract_dates([ocr_box(f"EXP {value}")]), [])

    def test_grocery_date_formats_are_recognized(self):
        expected = {
            "15/12/2026": "2026-12-15",
            "15-12-2026": "2026-12-15",
            "15.12.2026": "2026-12-15",
            "2026-12-15": "2026-12-15",
            "15/12/26": "2026-12-15",
            "15-12-26": "2026-12-15",
            "15 Dec 2026": "2026-12-15",
            "15 December 2026": "2026-12-15",
            "DEC 15 2026": "2026-12-15",
            "December 15, 2026": "2026-12-15",
            "  15    dEcEmBeR   2026  ": "2026-12-15",
            "dEc 15 2026": "2026-12-15",
            "Dec 15, 2026": "2026-12-15",
        }

        for value, normalized in expected.items():
            with self.subTest(value=value):
                result = self.scan([ocr_box(f"EXP {value}")])

                self.assertEqual(result["suggested_expiry_date"], normalized)
                self.assertEqual(result["detected_dates"][0]["expiry_date"], normalized)
                self.assertEqual(result["detected_dates"][0]["label_type"], "expiry")

    def test_month_name_manufacturing_date_is_not_suggested_as_expiry(self):
        result = self.scan([ocr_box("MFG DATE 15 December 2026")])

        self.assertIsNone(result["suggested_expiry_date"])
        self.assertEqual(result["detected_dates"][0]["expiry_date"], "2026-12-15")
        self.assertEqual(result["detected_dates"][0]["label_type"], "manufacturing")

    def test_month_name_expiry_is_selected_when_mfg_and_exp_are_both_present(self):
        result = self.scan([
            ocr_box("MFG 01 January 2026 EXP 15 December 2026"),
        ])

        self.assertEqual(result["suggested_expiry_date"], "2026-12-15")
        labels = {
            entry["expiry_date"]: entry["label_type"]
            for entry in result["detected_dates"]
        }
        self.assertEqual(labels["2026-01-01"], "manufacturing")
        self.assertEqual(labels["2026-12-15"], "expiry")

    def test_supported_expiry_labels_associate_month_name_dates(self):
        for label in ("EXP", "EXPIRY", "USE BY", "BEST BEFORE"):
            with self.subTest(label=label):
                result = self.scan([ocr_box(f"{label} 15 Dec 2026")])

                self.assertEqual(result["suggested_expiry_date"], "2026-12-15")
                self.assertEqual(
                    result["detected_dates"][0]["label_type"],
                    "expiry",
                )

    def test_two_digit_year_pivot_is_consistent(self):
        self.assertEqual(parse_product_date("15/12/69").isoformat(), "2069-12-15")
        self.assertEqual(parse_product_date("15/12/70").isoformat(), "1970-12-15")

    def test_date_split_across_ocr_boxes_is_reassembled(self):
        results = [
            ocr_box("BEST BEFORE", x=0),
            ocr_box("15", x=130),
            ocr_box("/", x=150),
            ocr_box("12", x=160),
            ocr_box("/", x=180),
            ocr_box("2026", x=190),
        ]

        candidates = extract_dates(results)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["date"].isoformat(), "2026-12-15")
        self.assertEqual(candidates[0]["label_type"], "expiry")

    def test_month_name_date_split_across_ocr_boxes_is_reassembled(self):
        results = [
            ocr_box("EXP", x=0),
            ocr_box("15", x=40),
            ocr_box("Dec", x=62),
            ocr_box("2026", x=94),
        ]

        candidates = extract_dates(results)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["date"].isoformat(), "2026-12-15")
        self.assertEqual(candidates[0]["label_type"], "expiry")

    def test_low_confidence_date_is_not_suggested(self):
        result = self.scan([ocr_box("EXP 15/12/2026", confidence=0.3)])

        self.assertIsNone(result["suggested_expiry_date"])


class BatchNumberDetectorTests(unittest.TestCase):
    def test_clearly_labeled_batch_number_is_extracted(self):
        for label in ("BATCH NO.: BCH-9012", "BATCH CODE: BCH-9012"):
            with self.subTest(label=label):
                result = extract_batch_number([ocr_box(label)])
                self.assertEqual(result["batch_number"], "BCH-9012")

    def test_clearly_labeled_lot_number_is_extracted_across_boxes(self):
        result = extract_batch_number([
            ocr_box("LOT NO", x=0),
            ocr_box("LOT77A", x=100),
        ])

        self.assertEqual(result["batch_number"], "LOT77A")

    def test_missing_batch_number_returns_none(self):
        self.assertIsNone(extract_batch_number([ocr_box("EXP 15/12/2026")]))
        self.assertIsNone(extract_batch_number([ocr_box("BATCH NO")]))

    def test_unrelated_numbers_and_barcode_lengths_are_rejected(self):
        self.assertIsNone(extract_batch_number([
            ocr_box("SKU AB123 UPC 012345678901"),
        ]))
        self.assertIsNone(extract_batch_number([
            ocr_box("LOT NO 123456789012"),
        ]))


if __name__ == "__main__":
    unittest.main()
