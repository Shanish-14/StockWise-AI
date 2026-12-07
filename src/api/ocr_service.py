import re
from pathlib import Path

import easyocr

from src.expiry.date_detector import (
    MIN_OCR_CONFIDENCE,
    _span_confidence,
    extract_dates,
    group_ocr_lines,
    parse_product_date,
)


_reader = None
_BATCH_LABEL_PATTERN = re.compile(
    r"\b(?:BATCH|LOT)(?:\s+(?:NO|NUMBER|CODE))?\b\.?",
    re.IGNORECASE,
)
_BATCH_VALUE_PATTERN = re.compile(
    r"^\s*[:#-]?\s*([A-Z0-9]+(?:\s*[-/]\s*[A-Z0-9]+)*)",
    re.IGNORECASE,
)
_DATE_LIKE_CODE_PATTERN = re.compile(
    r"^\d{1,4}[-/]\d{1,2}[-/]\d{1,4}$"
)
_BARCODE_LENGTHS = {8, 12, 13, 14}


def get_reader():
    global _reader

    if _reader is None:
        print("Loading EasyOCR model...")
        _reader = easyocr.Reader(["en"], gpu=False)
        print("EasyOCR model loaded successfully.")

    return _reader


def _clean_batch_code(value):
    code = re.sub(r"\s*([-/])\s*", r"\1", value.strip())
    code = code.strip("-/")
    if (
        len(code) < 2
        or len(code) > 32
        or not re.fullmatch(r"[A-Z0-9][A-Z0-9/-]*", code, re.IGNORECASE)
        or not any(character.isdigit() for character in code)
        or _DATE_LIKE_CODE_PATTERN.fullmatch(code)
        or (code.isdigit() and len(code) in _BARCODE_LENGTHS)
        or parse_product_date(code) is not None
    ):
        return None
    return code


def extract_batch_number(ocr_results):
    candidates = []
    lines = group_ocr_lines(ocr_results)

    for line in lines:
        for label in _BATCH_LABEL_PATTERN.finditer(line["text"]):
            tail = line["text"][label.end():]
            value_match = _BATCH_VALUE_PATTERN.match(tail)
            if not value_match:
                continue

            code = _clean_batch_code(value_match.group(1))
            if code is None:
                continue

            value_start = label.end() + value_match.start(1)
            value_end = label.end() + value_match.end(1)
            confidence = _span_confidence(line, value_start, value_end)
            if confidence < MIN_OCR_CONFIDENCE:
                continue

            candidates.append({
                "batch_number": code,
                "confidence": confidence,
            })

    if not candidates:
        return None

    candidates.sort(key=lambda candidate: candidate["confidence"], reverse=True)
    best = candidates[0]
    if (
        len(candidates) > 1
        and candidates[1]["batch_number"] != best["batch_number"]
        and candidates[1]["confidence"] == best["confidence"]
    ):
        return None
    return best


def scan_product_image(image_path: str):
    image_path = Path(image_path)
    if not image_path.exists():
        raise FileNotFoundError(f"Image not found: {image_path}")

    ocr_results = get_reader().readtext(str(image_path))
    extracted_text = " ".join(
        str(text) for _, text, _ in ocr_results
    )

    candidates = extract_dates(ocr_results)
    detected_dates = [
        {
            "expiry_date": candidate["date"].isoformat(),
            "confidence": round(candidate["confidence"], 4),
            "score": candidate["score"],
            "detection_method": "keyword_detector",
            "label_type": candidate["label_type"],
        }
        for candidate in candidates
    ]

    reliable_expiry_dates = [
        candidate for candidate in candidates
        if candidate["label_type"] == "expiry"
        and candidate["confidence"] >= MIN_OCR_CONFIDENCE
    ]
    reliable_expiry_dates.sort(
        key=lambda candidate: (
            -candidate["score"],
            -candidate["confidence"],
        )
    )

    batch_suggestion = extract_batch_number(ocr_results)
    suggested_expiry_date = (
        reliable_expiry_dates[0]["date"].isoformat()
        if reliable_expiry_dates else None
    )

    return {
        "success": True,
        "extracted_text": extracted_text,
        "total_dates_found": len(detected_dates),
        "detected_dates": detected_dates,
        "suggested_expiry_date": suggested_expiry_date,
        "suggested_batch_number": (
            batch_suggestion["batch_number"] if batch_suggestion else None
        ),
        "suggested_batch_confidence": (
            round(batch_suggestion["confidence"], 4)
            if batch_suggestion else None
        ),
    }
