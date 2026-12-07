import math
import re
from calendar import month_abbr, month_name
from datetime import date


MIN_OCR_CONFIDENCE = 0.5
MAX_LABEL_DISTANCE = 120

_DATE_PATTERN = re.compile(
    r"""
    (?<![A-Z0-9])
    (?:
        \d{4}(?:\s*[-./]\s*|\s+)\d{1,2}(?:\s*[-./]\s*|\s+)\d{1,2}
        |
        \d{1,2}(?:\s*[-./]\s*|\s+)\d{1,2}(?:\s*[-./]\s*|\s+)\d{2,4}
        |
        \d{1,2}\s+[A-Z]{3,9}\s+\d{2,4}
        |
        [A-Z]{3,9}\s+\d{1,2},?\s+\d{2,4}
    )
    (?![A-Z0-9])
    """,
    re.IGNORECASE | re.VERBOSE,
)

_EXPIRY_LABEL_PATTERN = re.compile(
    r"\b(?:BEST[\s-]*BEFORE|BEST[\s-]*BY|SELL[\s-]*BY|"
    r"USE[\s-]*(?:BY|BEFORE)|EXPIRY|EXPIRATION|EXPIRES?|EXP|BBE|BBD)"
    r"(?:[\s-]*DATE)?\b",
    re.IGNORECASE,
)

_MANUFACTURING_LABEL_PATTERN = re.compile(
    r"\b(?:MFG|MFD|MANUFACTURED|MANUFACTURING(?:\s+DATE)?|"
    r"DATE\s+OF\s+MANUFACTURE|"
    r"PRODUCTION(?:\s+DATE)?|PROD(?:UCTION)?(?:\s+DATE)?|"
    r"PACKED\s+ON|PKD(?:\s+ON)?)\b",
    re.IGNORECASE,
)


def _read_box(result):
    try:
        bbox, text, confidence = result
        points = [(float(point[0]), float(point[1])) for point in bbox]
        if not points or not str(text).strip():
            return None

        x_values = [point[0] for point in points]
        y_values = [point[1] for point in points]
        confidence = float(confidence)
        if not math.isfinite(confidence):
            return None

        return {
            "text": str(text).strip(),
            "confidence": confidence,
            "left": min(x_values),
            "right": max(x_values),
            "top": min(y_values),
            "bottom": max(y_values),
            "x": (min(x_values) + max(x_values)) / 2,
            "y": (min(y_values) + max(y_values)) / 2,
            "height": max(1.0, max(y_values) - min(y_values)),
        }
    except (TypeError, ValueError, IndexError):
        return None


def group_ocr_lines(ocr_results):
    """Group nearby OCR boxes into lines while retaining each box's text span."""
    lines = []

    for result in ocr_results or []:
        token = _read_box(result)
        if token is None:
            continue

        matching_lines = []
        for line in lines:
            overlap = max(
                0.0,
                min(token["bottom"], line["bottom"])
                - max(token["top"], line["top"]),
            )
            min_height = min(token["height"], line["height"])
            center_gap = abs(token["y"] - line["y"])
            if overlap / min_height >= 0.35 or center_gap <= max(4.0, min_height * 0.4):
                matching_lines.append((center_gap, line))

        if matching_lines:
            _, line = min(matching_lines, key=lambda match: match[0])
            line["tokens"].append(token)
            line["top"] = min(line["top"], token["top"])
            line["bottom"] = max(line["bottom"], token["bottom"])
            line["height"] = max(1.0, line["bottom"] - line["top"])
            line["y"] = sum(item["y"] for item in line["tokens"]) / len(line["tokens"])
        else:
            lines.append({
                "tokens": [token],
                "top": token["top"],
                "bottom": token["bottom"],
                "height": token["height"],
                "x": token["x"],
                "y": token["y"],
            })

    for line in lines:
        line["tokens"].sort(key=lambda token: token["x"])
        parts = []
        cursor = 0
        for token in line["tokens"]:
            if parts:
                parts.append(" ")
                cursor += 1
            token["start"] = cursor
            parts.append(token["text"])
            cursor += len(token["text"])
            token["end"] = cursor

        line["text"] = "".join(parts)
        line["x"] = sum(token["x"] for token in line["tokens"]) / len(line["tokens"])

    return sorted(lines, key=lambda line: (line["y"], line["x"]))


def _tokens_for_span(line, start, end):
    return [
        token for token in line["tokens"]
        if token["end"] > start and token["start"] < end
    ]


def _span_confidence(line, start, end):
    tokens = _tokens_for_span(line, start, end)
    if not tokens:
        return 0.0
    return sum(token["confidence"] for token in tokens) / len(tokens)


def _span_position(line, start, end):
    tokens = _tokens_for_span(line, start, end)
    if not tokens:
        return line["x"], line["y"]
    return (
        sum(token["x"] for token in tokens) / len(tokens),
        sum(token["y"] for token in tokens) / len(tokens),
    )


def _label_records(lines):
    labels = []
    for line_index, line in enumerate(lines):
        for label_type, pattern in (
            ("expiry", _EXPIRY_LABEL_PATTERN),
            ("manufacturing", _MANUFACTURING_LABEL_PATTERN),
        ):
            for match in pattern.finditer(line["text"]):
                labels.append({
                    "type": label_type,
                    "line_index": line_index,
                    "start": match.start(),
                    "end": match.end(),
                    "position": _span_position(line, match.start(), match.end()),
                    "confidence": _span_confidence(line, match.start(), match.end()),
                })
    return labels


def _associate_label(line_index, start, end, position, labels):
    same_line_labels = [
        label for label in labels
        if label["line_index"] == line_index
        and label["confidence"] >= MIN_OCR_CONFIDENCE
    ]

    if same_line_labels:
        def text_distance(label):
            if label["end"] < start:
                return start - label["end"]
            if end < label["start"]:
                return label["start"] - end
            return 0

        ranked = sorted(
            (
                (text_distance(label), math.dist(position, label["position"]), label)
                for label in same_line_labels
            ),
            key=lambda item: (item[0], item[1]),
        )
        if ranked[0][0] > 40:
            return "unknown", 0
        equally_close = [
            item for item in ranked
            if item[0] - ranked[0][0] <= 2
        ]
        if len(equally_close) > 1:
            spatially_ranked = sorted(equally_close, key=lambda item: item[1])
            if spatially_ranked[1][1] - spatially_ranked[0][1] > 5:
                nearest = spatially_ranked[0]
            else:
                preceding = [
                    item for item in equally_close
                    if item[2]["end"] <= start
                ]
                if len(preceding) == 1:
                    nearest = preceding[0]
                else:
                    return "ambiguous", 0
        else:
            nearest = ranked[0]

        return nearest[2]["type"], max(1, 100 - nearest[0])

    nearby = []
    for label in labels:
        if label["confidence"] < MIN_OCR_CONFIDENCE:
            continue
        distance = math.dist(position, label["position"])
        if distance <= MAX_LABEL_DISTANCE:
            nearby.append((distance, label))

    if not nearby:
        return "unknown", 0

    nearby.sort(key=lambda item: item[0])
    if (
        len(nearby) > 1
        and nearby[0][1]["type"] != nearby[1][1]["type"]
        and abs(nearby[0][0] - nearby[1][0]) < 8
    ):
        return "ambiguous", 0

    score = max(1, 50 - int(nearby[0][0] / 3))
    return nearby[0][1]["type"], score


def _expand_two_digit_year(year):
    value = int(year)
    if len(year) == 2:
        return 2000 + value if value <= 69 else 1900 + value
    return value


def parse_product_date(value):
    """Parse supported package dates; two-digit years 00-69 map to 2000-2069,
    and 70-99 map to 1970-1999.
    """
    value = value.strip().replace(",", " ")
    value = re.sub(r"\s*([./-])\s*", r"\1", value)
    value = re.sub(r"\s+", " ", value)

    numeric_parts = re.split(r"[-./]|\s+", value)
    if len(numeric_parts) == 3 and all(part.isdigit() for part in numeric_parts):
        first, second, third = numeric_parts
        if len(first) == 4:
            year, month, day = int(first), int(second), int(third)
        else:
            day, month, year = int(first), int(second), _expand_two_digit_year(third)
        try:
            return date(year, month, day)
        except ValueError:
            return None

    month_values = {}
    for month in range(1, 13):
        month_values[month_name[month].lower()] = month
        month_values[month_abbr[month].lower()] = month
    month_values["sept"] = 9

    day_first = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{2,4})", value)
    month_first = re.fullmatch(r"([A-Za-z]{3,9})\s+(\d{1,2})\s+(\d{2,4})", value)
    if day_first:
        day_text, month_text, year_text = day_first.groups()
    elif month_first:
        month_text, day_text, year_text = month_first.groups()
    else:
        return None

    month = month_values.get(month_text.lower())
    if month is None:
        return None

    try:
        return date(_expand_two_digit_year(year_text), month, int(day_text))
    except ValueError:
        return None


def extract_dates(ocr_results):
    lines = group_ocr_lines(ocr_results)
    labels = _label_records(lines)
    candidates_by_date = {}

    for line_index, line in enumerate(lines):
        for match in _DATE_PATTERN.finditer(line["text"]):
            parsed_date = parse_product_date(match.group())
            if parsed_date is None:
                continue

            confidence = _span_confidence(line, match.start(), match.end())
            position = _span_position(line, match.start(), match.end())
            label_type, score = _associate_label(
                line_index,
                match.start(),
                match.end(),
                position,
                labels,
            )
            candidates_by_date.setdefault(parsed_date, []).append({
                "date": parsed_date,
                "position": position,
                "confidence": confidence,
                "score": score,
                "label_type": label_type,
            })

    candidates = []
    for parsed_date, date_candidates in candidates_by_date.items():
        types = {candidate["label_type"] for candidate in date_candidates}
        if "manufacturing" in types and "expiry" in types:
            final_type = "ambiguous"
        elif "expiry" in types:
            final_type = "expiry"
        elif "manufacturing" in types:
            final_type = "manufacturing"
        elif "ambiguous" in types:
            final_type = "ambiguous"
        else:
            final_type = "unknown"

        best = max(
            date_candidates,
            key=lambda candidate: (candidate["score"], candidate["confidence"]),
        ).copy()
        best["label_type"] = final_type
        candidates.append(best)

    label_priority = {"expiry": 0, "manufacturing": 1, "ambiguous": 2, "unknown": 3}
    return sorted(
        candidates,
        key=lambda candidate: (
            label_priority[candidate["label_type"]],
            -candidate["score"],
            -candidate["confidence"],
        ),
    )
