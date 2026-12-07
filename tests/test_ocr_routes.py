import asyncio
from io import BytesIO
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from src.api.ocr_routes import (
    MAX_IMAGE_SIZE,
    IMAGE_READ_CHUNK_SIZE,
    _read_image_with_limit,
    router as ocr_router,
)


def image_bytes(image_format):
    buffer = BytesIO()
    Image.new("RGB", (2, 2), color=(20, 80, 120)).save(buffer, format=image_format)
    return buffer.getvalue()


class OcrRouteTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(ocr_router)
        self.client = TestClient(app)
        self.successful_result = {
            "success": True,
            "extracted_text": "EXP 15/12/2026",
            "total_dates_found": 1,
            "detected_dates": [],
            "suggested_expiry_date": "2026-12-15",
            "suggested_batch_number": None,
            "suggested_batch_confidence": None,
        }

    def tearDown(self):
        self.client.close()

    def test_valid_jpg_jpeg_png_and_webp_uploads_are_accepted(self):
        formats = [
            ("label.jpg", "JPEG", "image/jpeg"),
            ("label.jpeg", "JPEG", "image/jpeg"),
            ("label.png", "PNG", "image/png"),
            ("label.webp", "WEBP", "image/webp"),
        ]

        for filename, image_format, content_type in formats:
            with self.subTest(filename=filename):
                with patch(
                    "src.api.ocr_routes.scan_product_image",
                    return_value=self.successful_result,
                ) as scan:
                    response = self.client.post(
                        "/api/expiry/scan",
                        files={"image": (filename, image_bytes(image_format), content_type)},
                    )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), self.successful_result)
                scan.assert_called_once()

    def test_month_name_expiry_flows_from_mocked_ocr_to_api_response(self):
        reader = Mock()
        reader.readtext.return_value = [
            (
                [[0, 0], [220, 0], [220, 20], [0, 20]],
                "EXP 15 Dec 2026",
                0.98,
            ),
        ]

        with patch("src.api.ocr_service.get_reader", return_value=reader):
            response = self.client.post(
                "/api/expiry/scan",
                files={"image": ("label.png", image_bytes("PNG"), "image/png")},
            )

        body = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(body["suggested_expiry_date"], "2026-12-15")
        self.assertEqual(body["detected_dates"][0]["expiry_date"], "2026-12-15")
        self.assertEqual(body["detected_dates"][0]["label_type"], "expiry")
        self.assertEqual(
            set(body),
            {
                "success",
                "extracted_text",
                "total_dates_found",
                "detected_dates",
                "suggested_expiry_date",
                "suggested_batch_number",
                "suggested_batch_confidence",
            },
        )
        reader.readtext.assert_called_once()

    def test_empty_upload_is_rejected(self):
        response = self.client.post(
            "/api/expiry/scan",
            files={"image": ("empty.jpg", b"", "image/jpeg")},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"], "Uploaded image is empty.")

    def test_unsupported_extension_is_rejected(self):
        response = self.client.post(
            "/api/expiry/scan",
            files={"image": ("label.gif", b"GIF89a", "image/gif")},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("Only JPG", response.json()["detail"])

    def test_invalid_signature_and_malformed_image_are_rejected(self):
        invalid_signature = self.client.post(
            "/api/expiry/scan",
            files={"image": ("label.jpg", b"not a jpeg", "image/jpeg")},
        )
        malformed_jpeg = self.client.post(
            "/api/expiry/scan",
            files={"image": ("label.jpg", b"\xff\xd8\xffnot a complete jpeg", "image/jpeg")},
        )

        self.assertEqual(invalid_signature.status_code, 400)
        self.assertEqual(malformed_jpeg.status_code, 400)
        self.assertIn("malformed", malformed_jpeg.json()["detail"])

    def test_extension_must_match_image_content(self):
        response = self.client.post(
            "/api/expiry/scan",
            files={"image": ("label.jpg", image_bytes("PNG"), "image/jpeg")},
        )

        self.assertEqual(response.status_code, 400)

    def test_oversized_upload_is_rejected(self):
        content = b"\xff\xd8\xff" + b"x" * (MAX_IMAGE_SIZE - 2)
        response = self.client.post(
            "/api/expiry/scan",
            files={"image": ("large.jpg", content, "image/jpeg")},
        )

        self.assertEqual(response.status_code, 413)

    def test_limited_reader_stops_after_first_byte_over_limit(self):
        class TrackingUpload:
            def __init__(self):
                self.content = b"x" * (MAX_IMAGE_SIZE + 100)
                self.offset = 0
                self.requested_sizes = []

            async def read(self, size):
                self.requested_sizes.append(size)
                chunk = self.content[self.offset:self.offset + size]
                self.offset += len(chunk)
                return chunk

        upload = TrackingUpload()
        with self.assertRaises(HTTPException) as raised:
            asyncio.run(_read_image_with_limit(upload))

        self.assertEqual(raised.exception.status_code, 413)
        self.assertEqual(upload.offset, MAX_IMAGE_SIZE + 1)
        self.assertTrue(all(size <= IMAGE_READ_CHUNK_SIZE for size in upload.requested_sizes))

    def test_missing_upload_is_rejected(self):
        response = self.client.post("/api/expiry/scan")

        self.assertEqual(response.status_code, 422)

    def test_no_reliable_expiry_date_is_returned_without_changing_response_shape(self):
        no_date_result = {
            **self.successful_result,
            "total_dates_found": 0,
            "detected_dates": [],
            "suggested_expiry_date": None,
        }
        with patch(
            "src.api.ocr_routes.scan_product_image",
            return_value=no_date_result,
        ):
            response = self.client.post(
                "/api/expiry/scan",
                files={"image": ("label.png", image_bytes("PNG"), "image/png")},
            )

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["suggested_expiry_date"])
        self.assertIn("detected_dates", response.json())

    def test_ocr_failure_is_logged_and_does_not_expose_exception_details(self):
        with self.assertLogs("src.api.ocr_routes", level="ERROR"):
            with patch(
                "src.api.ocr_routes.scan_product_image",
                side_effect=RuntimeError("internal model path and details"),
            ):
                response = self.client.post(
                    "/api/expiry/scan",
                    files={"image": ("label.png", image_bytes("PNG"), "image/png")},
                )

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("internal model path", response.json()["detail"])
        self.assertIn("OCR processing failed", response.json()["detail"])

    def test_temporary_image_is_removed_after_scan(self):
        scanned_path = []

        def verify_temporary_file(path):
            scanned_path.append(path)
            from pathlib import Path

            self.assertTrue(Path(path).exists())
            return self.successful_result

        with patch(
            "src.api.ocr_routes.scan_product_image",
            side_effect=verify_temporary_file,
        ):
            response = self.client.post(
                "/api/expiry/scan",
                files={"image": ("label.png", image_bytes("PNG"), "image/png")},
            )

        from pathlib import Path

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(scanned_path), 1)
        self.assertFalse(Path(scanned_path[0]).exists())


if __name__ == "__main__":
    unittest.main()
