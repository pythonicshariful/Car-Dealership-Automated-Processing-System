from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from functools import lru_cache
import shutil
from pathlib import Path
from typing import Any, Dict, Iterable, List, Literal

import google.generativeai as genai
import pandas as pd
from PIL import Image, ImageDraw, ImageFont
from google import genai as google_genai
from google.genai import types as genai_types
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from settings import GEMINI_API_KEY

ImageMode = Literal["template", "api"]

MODEL_NAME = "gemini-2.5-flash"
IMAGE_API_MODEL = "imagen-4.0-generate-001"
PROMPT_TEMPLATE = (
    "You are reading a car sales PDF (often German). Extract and return ONLY a valid JSON "
    "object with this exact structure:\n"
    "{\n"
    '  "Model": "",\n'
    '  "Price": "",\n'
    '  "Mileage": "",\n'
    '  "First Registration": "",\n'
    '  "Equipment": "",\n'
    '  "Salesperson": ""\n'
    "}\n"
    "Populate values exactly as written in the document. If a value is missing, leave it blank."
)
API_IMAGE_PROMPT = (
    "Create a premium social media visual for a German car dealership. Highlight the vehicle "
    "with strong studio lighting, a clean reflective floor, and a dramatic diagonal accent "
    "band using colors #162238 and #21365C plus accent #F5A623. Include tasteful overlay "
    "text areas but keep them minimal. Emphasize modern automotive photography and luxury vibes. "
    "No people, only the vehicle."
)
OFFER_COPY_PROMPT = (
    "Du bist ein Automotive-KI-Berater. Formuliere einen verkaufsstarken Angebotstext auf Deutsch. "
    "Nutze maximal 4 Sätze und bleibe unter 120 Wörtern. Antworte ausschließlich als JSON im Format:\n"
    "{\n"
    '  "headline": "",\n'
    '  "intro": "",\n'
    '  "bullet_points": ["", "", ""],\n'
    '  "closing": ""\n'
    "}\n"
    "• headline: ein kurzer Hook (max. 70 Zeichen)\n"
    "• intro: 1–2 Sätze, die Emotion und Nutzen verbinden\n"
    "• bullet_points: genau drei prägnante Vorteile ohne führende Sonderzeichen\n"
    "• closing: klare Handlungsaufforderung\n"
    "Sprache: Deutsch, Ton: Premium-Autohaus, keine Emojis."
)

INSTAGRAM_SIZE = (1080, 1080)
FACEBOOK_SIZE = (1200, 628)
INCOMING_DIR = "incoming_pdfs"
OUTPUT_DIR = "output"
DEFAULT_IMAGE_MODE: ImageMode = "template"


def _env_flag(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in {"1", "true", "yes", "on"}


# Lightweight mode skips the AI vehicle render / XLSX export and forces
# template-based social assets (useful on small/free-tier hosts).
LIGHTWEIGHT_MODE = _env_flag("LIGHTWEIGHT_MODE", "0")
ENABLE_VEHICLE_RENDER = _env_flag(
    "ENABLE_VEHICLE_RENDER", "0" if LIGHTWEIGHT_MODE else "1"
)
WRITE_XLSX_EXPORT = not _env_flag(
    "DISABLE_XLSX_EXPORT", "1" if LIGHTWEIGHT_MODE else "0"
)
TEXT_MODEL_TIMEOUT = float(os.environ.get("TEXT_MODEL_TIMEOUT", "120"))
MAX_PARALLEL_AI_TASKS = int(os.environ.get("MAX_PARALLEL_AI_TASKS", "3"))

BRAND = {
    "primary_bg": (27, 31, 42),
    "secondary_bg": (157, 36, 25),
    "accent": (209, 43, 38),
    "accent_alt": (245, 166, 35),
    "text_light": (255, 255, 255),
    "text_muted": (210, 210, 210),
    "logo": (200, 200, 200),
}

_TEXT_MODEL = None
_IMAGE_CLIENT = None


def _require_api_key() -> str:
    if not GEMINI_API_KEY:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Export it as an environment variable "
            "(see config.py.example) before processing PDFs."
        )
    return GEMINI_API_KEY


def _text_model():
    global _TEXT_MODEL
    if _TEXT_MODEL is None:
        genai.configure(api_key=_require_api_key())
        _TEXT_MODEL = genai.GenerativeModel(MODEL_NAME)
    return _TEXT_MODEL


def _image_client():
    global _IMAGE_CLIENT
    if _IMAGE_CLIENT is None:
        _IMAGE_CLIENT = google_genai.Client(api_key=_require_api_key())
    return _IMAGE_CLIENT


def _request_options(timeout: float | None = None) -> Dict[str, float]:
    """Unify timeout handling for all Gemini text calls."""
    return {"timeout": timeout or TEXT_MODEL_TIMEOUT}


def _extract_json_block(text: str) -> str | None:
    text = (text or "").strip()
    if not text:
        return None
    if text.startswith("{") and text.endswith("}"):
        return text
    start = text.find("{")
    end = text.rfind("}") + 1
    if start != -1 and end > start:
        return text[start:end]
    return None


def ensure_directories(*paths: Iterable[os.PathLike | str]) -> None:
    for path in paths:
        Path(path).mkdir(parents=True, exist_ok=True)


def extract_vehicle_info(pdf_path: str) -> Dict[str, str] | None:
    """Send the PDF to Gemini and parse the structured JSON response."""
    vehicle_info_text = ""
    try:
        with open(pdf_path, "rb") as pdf_file:
            pdf_bytes = pdf_file.read()

        response = _text_model().generate_content(
            [
                PROMPT_TEMPLATE,
                {"mime_type": "application/pdf", "data": pdf_bytes},
            ],
            request_options=_request_options(),
        )

        vehicle_info_text = (response.text or "").strip()
        print(f"Extracted vehicle information from {pdf_path}:\n{vehicle_info_text}\n")

        json_str = _extract_json_block(vehicle_info_text)
        if not json_str:
            raise json.JSONDecodeError("No valid JSON found", vehicle_info_text, 0)
        vehicle_info = json.loads(json_str)
        return vehicle_info

    except json.JSONDecodeError as e:
        print(f"Could not convert to JSON. Error: {str(e)}")
        print("Raw response:", vehicle_info_text)
        return None
    except Exception as e:
        print(f"An error occurred while processing {pdf_path}: {str(e)}")
        return None


def sanitize_record(raw_record: Dict[str, str]) -> Dict[str, str]:
    """Guarantee each field exists and strip whitespace."""
    keys = ["Model", "Price", "Mileage", "First Registration", "Equipment", "Salesperson"]
    sanitized = {key: str(raw_record.get(key, "") or "").strip() for key in keys}
    return sanitized


@lru_cache(maxsize=32)
def _load_font(
    size: int, variant: Literal["regular", "bold", "italic", "bolditalic"] = "regular"
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Try to load a truetype font variant; fall back to default if unavailable."""

    font_candidates = {
        "regular": ["arial.ttf", "Arial.ttf"],
        "bold": ["arialbd.ttf", "Arial Bold.ttf", "arial.ttf"],
        "italic": ["ariali.ttf", "Arial Italic.ttf", "arial.ttf"],
        "bolditalic": ["arialbi.ttf", "Arial Bold Italic.ttf", "arial.ttf"],
    }
    for font_name in font_candidates.get(variant, []):
        try:
            return ImageFont.truetype(font_name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _draw_brand_logo(draw: ImageDraw.ImageDraw, brand_logo_path: Path | None, brand_kit: Dict[str, Any]) -> None:
    if brand_logo_path and Path(brand_logo_path).exists():
        logo = Image.open(brand_logo_path).convert("RGBA")
        max_width = 280
        scale = min(1.0, max_width / logo.width)
        new_size = (int(logo.width * scale), int(logo.height * scale))
        logo = logo.resize(new_size, Image.LANCZOS)
        draw.im.paste(logo, (40, 40), logo)
        return
    brand_name = brand_kit.get("brand_name", "Autohaus")
    font = _load_font(48)
    draw.text((60, 60), brand_name, font=font, fill=(255, 255, 255))


def generate_social_image_template(
    record: Dict[str, str],
    size: tuple[int, int],
    output_path: Path,
    title: str,
    brand_kit: Dict[str, Any],
    brand_logo_path: Path | None = None,
    vehicle_image_path: Path | None = None,
) -> None:
    palette = brand_kit.get("palette", {})
    primary = _hex_to_rgb(palette.get("primary", ""), BRAND["primary_bg"])
    secondary = _hex_to_rgb(palette.get("secondary", ""), BRAND["secondary_bg"])
    accent = _hex_to_rgb(palette.get("accent", ""), BRAND["accent"])
    neutral = _hex_to_rgb(palette.get("neutral", ""), (20, 28, 44))

    image = Image.new("RGB", size, color=primary)
    draw = ImageDraw.Draw(image)

    # Gradient background
    for y in range(size[1]):
        mix = y / size[1]
        r = int(primary[0] * (1 - mix) + secondary[0] * (mix * 0.6))
        g = int(primary[1] * (1 - mix) + secondary[1] * (mix * 0.6))
        b = int(primary[2] * (1 - mix) + secondary[2] * (mix * 0.6))
        draw.line([(0, y), (size[0], y)], fill=(r, g, b))

    # Accent overlay
    overlay_height = int(size[1] * 0.55)
    draw.polygon(
        [
            (0, int(overlay_height * 0.2)),
            (size[0], 0),
            (size[0], overlay_height),
            (0, int(overlay_height * 0.55)),
        ],
        fill=secondary,
    )
    draw.rectangle([0, overlay_height, size[0], size[1]], fill=neutral)

    _draw_brand_logo(draw, brand_logo_path, brand_kit)

    title_font = _load_font(64 if size[0] >= 1080 else 48)
    body_font = _load_font(36 if size[0] >= 1080 else 30)
    small_font = _load_font(24)

    draw.text((60, 180), title.upper(), font=title_font, fill=(255, 255, 255))
    tagline = brand_kit.get("tagline", "Premium Gebrauchtwagen-Angebot")
    draw.text((60, 240), tagline, font=_load_font(28), fill=(220, 226, 240))

    # Vehicle image placement
    if vehicle_image_path and Path(vehicle_image_path).exists():
        car = Image.open(vehicle_image_path).convert("RGBA")
        target_width = int(size[0] * 0.55)
        scale = target_width / car.width
        new_size = (int(car.width * scale), int(car.height * scale))
        car = car.resize(new_size, Image.LANCZOS)
        car_x = size[0] - new_size[0] - 80
        car_y = int(overlay_height * 0.15)
        image.paste(car, (car_x, car_y), car)

    # Price badge
    badge_width = 360
    badge_height = 150
    badge_x = 60
    badge_y = overlay_height + 40
    draw.rounded_rectangle(
        [badge_x, badge_y, badge_x + badge_width, badge_y + badge_height],
        radius=28,
        fill=accent,
    )
    price_text = record["Price"] or "Preis auf Anfrage"
    draw.text(
        (badge_x + 30, badge_y + 40),
        price_text,
        font=_load_font(42),
        fill=primary,
    )
    model_line = record["Model"] or "Modell folgt"
    draw.text(
        (badge_x + 30, badge_y + 95),
        model_line[:32] + ("..." if len(model_line) > 32 else ""),
        font=_load_font(26),
        fill=primary,
    )

    # Spec grid
    grid_x = 60
    grid_y = badge_y + badge_height + 40
    specs = [
        ("Modell", record["Model"] or "TBD"),
        ("Laufleistung", record["Mileage"] or "-"),
        ("EZ", record["First Registration"] or "-"),
        ("Ausstattung", (record["Equipment"] or "Details folgen.")[:70] + ("..." if len(record["Equipment"]) > 70 else "")),
    ]
    for idx, (label, value) in enumerate(specs):
        block_y = grid_y + idx * 90
        draw.text((grid_x, block_y), label.upper(), font=small_font, fill=(200, 205, 220))
        draw.text((grid_x, block_y + 32), value, font=body_font, fill=(255, 255, 255))

    # Footer - clean single-logo strip
    footer_height = int(size[1] * 0.13)
    footer_y = size[1] - footer_height
    brand_name = brand_kit.get("brand_name", "Autohaus")

    footer_img = Image.new("RGBA", (size[0], footer_height))
    footer_draw = ImageDraw.Draw(footer_img)

    gradient_start = (12, 18, 28)
    gradient_end = (24, 34, 52)
    for x in range(size[0]):
        t = x / max(1, size[0] - 1)
        color = tuple(
            int(gradient_start[i] * (1 - t) + gradient_end[i] * t)
            for i in range(3)
        )
        footer_draw.line([(x, 0), (x, footer_height)], fill=color)

    accent_polygon = [
        (int(size[0] * 0.55), 0),
        (size[0], 0),
        (size[0], footer_height),
        (int(size[0] * 0.45), footer_height),
    ]
    footer_draw.polygon(accent_polygon, fill=(*accent, 90))
    footer_draw.line([(0, 0), (size[0], 0)], fill=(255, 255, 255, 40), width=1)

    logo_max_width = int(size[0] * 0.28)
    logo_max_height = footer_height - 20
    logo_x = (size[0] - logo_max_width) // 2
    logo_y = (footer_height - logo_max_height) // 2

    if brand_logo_path and Path(brand_logo_path).exists():
        try:
            logo = Image.open(brand_logo_path).convert("RGBA")
            scale = min(
                1.0,
                logo_max_width / max(1, logo.width),
                logo_max_height / max(1, logo.height),
            )
            new_logo_size = (int(logo.width * scale), int(logo.height * scale))
            logo = logo.resize(new_logo_size, Image.LANCZOS)
            centered_x = (size[0] - new_logo_size[0]) // 2
            centered_y = (footer_height - new_logo_size[1]) // 2
            footer_img.paste(logo, (centered_x, centered_y), logo)
        except Exception:
            footer_brand_font = _load_font(
                34 if size[0] >= 1080 else 28, variant="bold"
            )
            text_bbox = footer_draw.textbbox((0, 0), brand_name, font=footer_brand_font)
            text_width = text_bbox[2] - text_bbox[0]
            text_x = (size[0] - text_width) // 2
            text_y = (footer_height - 40) // 2
            footer_draw.text(
                (text_x, text_y), brand_name, font=footer_brand_font, fill=(255, 255, 255, 240)
            )
    else:
        footer_brand_font = _load_font(34 if size[0] >= 1080 else 28, variant="bold")
        text_bbox = footer_draw.textbbox((0, 0), brand_name, font=footer_brand_font)
        text_width = text_bbox[2] - text_bbox[0]
        text_x = (size[0] - text_width) // 2
        text_y = (footer_height - 40) // 2
        footer_draw.text(
            (text_x, text_y), brand_name, font=footer_brand_font, fill=(255, 255, 255, 240)
        )

    image.paste(footer_img, (0, footer_y), footer_img)

    image.save(output_path, format="JPEG")
    print(f"Generated social asset at {output_path}")


def build_api_prompt(record: Dict[str, str], channel: str) -> str:
    key_lines = [
        f"Vehicle model: {record['Model'] or 'Unspecified'}",
        f"Headline price: {record['Price'] or 'On request'}",
        f"Mileage: {record['Mileage'] or '-'}",
        f"First registration: {record['First Registration'] or '-'}",
        f"Channel: {channel}",
    ]
    return API_IMAGE_PROMPT + "\n" + "\n".join(key_lines)


def aspect_ratio_from_size(size: tuple[int, int]) -> str:
    width, height = size
    if height == 0:
        return "1:1"
    ratio = width / height
    if abs(ratio - 1) < 0.1:
        return "1:1"
    if ratio > 1:
        return "16:9" if ratio > 1.3 else "4:3"
    return "9:16" if ratio < 0.7 else "3:4"


def generate_social_image_via_api(
    record: Dict[str, str],
    size: tuple[int, int],
    output_path: Path,
    channel: str,
    brand_kit: Dict[str, Any],
    brand_logo_path: Path | None = None,
) -> None:
    prompt = build_api_prompt(record, channel)
    try:
        response = _image_client().models.generate_images(
            model=IMAGE_API_MODEL,
            prompt=prompt,
            config=genai_types.GenerateImagesConfig(
                number_of_images=1,
                aspect_ratio=aspect_ratio_from_size(size),
                include_rai_reason=True,
            ),
        )
        generated_images = getattr(response, "generated_images", None)
        if not generated_images:
            raise ValueError("No image returned by API.")
        raw_bytes = generated_images[0].image.image_bytes
        with open(output_path, "wb") as image_file:
            image_file.write(raw_bytes)
        _apply_brand_overlay(output_path, brand_kit, brand_logo_path)
        print(f"Generated API social asset at {output_path}")
    except Exception as exc:
        print(f"API image generation failed ({exc}); falling back to template rendering.")
        generate_social_image_template(
            record,
            size,
            output_path,
            "Automotive Highlight",
            brand_kit,
            brand_logo_path=brand_logo_path,
        )


def wrap_text(text: str, max_chars: int = 60) -> List[str]:
    words = text.split()
    lines: List[str] = []
    current = []
    for word in words:
        if sum(len(w) for w in current) + len(current) + len(word) > max_chars:
            lines.append(" ".join(current))
            current = [word]
        else:
            current.append(word)
    if current:
        lines.append(" ".join(current))
    return lines or [text]


def _rgb(color: tuple[int, int, int]) -> tuple[float, float, float]:
    """Convert 0-255 RGB tuples into ReportLab-friendly floats."""
    return tuple(channel / 255 for channel in color)


def _hex_to_rgb(code: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    code = (code or "").strip().lstrip("#")
    if len(code) not in {3, 6}:
        return fallback
    if len(code) == 3:
        code = "".join(ch * 2 for ch in code)
    try:
        r = int(code[0:2], 16)
        g = int(code[2:4], 16)
        b = int(code[4:6], 16)
        return (r, g, b)
    except ValueError:
        return fallback


def _default_offer_copy() -> Dict[str, Any]:
    return {
        "headline": "Exklusives Angebot für anspruchsvolle Fahrer.",
        "intro": "Dieses Fahrzeug verbindet moderne Technik mit verlässlicher Performance "
        "und ist sofort verfügbar.",
        "bullet_points": [
            "Top gepflegter Zustand mit transparenter Historie",
            "Attraktives Preis-Leistungs-Verhältnis bei voller Ausstattung",
            "Individuelle Beratung und flexible Finanzierungsoptionen",
        ],
        "closing": "Kontaktieren Sie uns für eine Probefahrt oder ein individuelles Angebot.",
    }


def _default_brand_kit() -> Dict[str, Any]:
    return {
        "brand_name": "Tepass Autohaus Gruppe",
        "tagline": "Ihr Partner rund um Mobilität.",
        "palette": {
            "primary": "#1B1F2A",
            "secondary": "#9D2419",
            "accent": "#D12B26",
            "neutral": "#F5F5F5",
        },
        "voice": "nahbar, serviceorientiert, kompetent",
        "logo_motif": "Wortbildmarke mit roter Akzentfläche.",
    }


def generate_brand_kit(record: Dict[str, str]) -> Dict[str, Any]:
    prompt = (
        "Du bist Brand-Strategist für ein deutsches Premium-Autohaus. "
        "Erstelle eine stimmige Markenidentität als reines JSON:\n"
        "{\n"
        '  "brand_name": "",\n'
        '  "tagline": "",\n'
        '  "palette": {\n'
        '     "primary": "#1B1F2A",\n'
        '     "secondary": "#9D2419",\n'
        '     "accent": "#D12B26",\n'
        '     "neutral": "#F5F5F5"\n'
        "  },\n"
        '  "voice": "",\n'
        '  "logo_motif": ""\n'
        "}\n"
        "Nutze die Fahrzeuginformationen als Kontext:\n"
        f"{json.dumps(record, ensure_ascii=False, indent=2)}"
    )
    try:
        response = _text_model().generate_content(prompt, request_options=_request_options())
        json_block = _extract_json_block(response.text or "")
        if not json_block:
            raise ValueError("Fehlende JSON-Antwort.")
        kit = json.loads(json_block)
        base = _default_brand_kit()
        palette = base["palette"].copy()
        palette.update(kit.get("palette") or {})
        base.update({k: kit.get(k, base[k]) for k in base if k != "palette"})
        base["palette"] = palette
        return base
    except Exception as exc:
        print(f"Brand kit generation failed: {exc}")
        return _default_brand_kit()


def generate_vehicle_render(record: Dict[str, str], output_path: Path) -> Path | None:
    if not ENABLE_VEHICLE_RENDER:
        print("Vehicle render skipped (ENABLE_VEHICLE_RENDER=0).")
        return None
    description = "\n".join(
        [
            f"Modell: {record['Model'] or 'Unbekannt'}",
            f"Preis: {record['Price'] or 'Auf Anfrage'}",
            f"Laufleistung: {record['Mileage'] or '-'}",
            f"Erstzulassung: {record['First Registration'] or '-'}",
        ]
    )
    prompt = (
        "Create a photorealistic studio photo of the described car in a premium showroom. "
        "Dramatic spot lighting, reflective black floor, no people, 3/4 angle."
        f"\n{description}"
    )
    try:
        response = _image_client().models.generate_images(
            model=IMAGE_API_MODEL,
            prompt=prompt,
            config=genai_types.GenerateImagesConfig(number_of_images=1, aspect_ratio="4:3"),
        )
        generated_images = getattr(response, "generated_images", None)
        if not generated_images:
            raise ValueError("No image returned.")
        raw_bytes = generated_images[0].image.image_bytes
        with open(output_path, "wb") as image_file:
            image_file.write(raw_bytes)
        print(f"Generated vehicle render at {output_path}")
        return output_path
    except Exception as exc:
        print(f"Vehicle render generation failed: {exc}")
        return None


def create_brand_logo(brand_kit: Dict[str, Any], output_path: Path) -> Path:
    palette = brand_kit.get("palette", {})
    primary = _hex_to_rgb(palette.get("primary", ""), BRAND["primary_bg"])
    accent = _hex_to_rgb(palette.get("accent", ""), BRAND["accent"])
    logo = Image.new("RGB", (640, 220), color=primary)
    draw = ImageDraw.Draw(logo)
    draw.rectangle([0, 0, 40, 220], fill=accent)
    brand_name = brand_kit.get("brand_name", "Tepass Schwelm GmbH + Co. KG")
    tagline = brand_kit.get("tagline", "")
    font_big = _load_font(64)
    font_small = _load_font(28)
    draw.text((80, 70), brand_name, font=font_big, fill=(255, 255, 255))
    if tagline:
        draw.text((80, 140), tagline, font=font_small, fill=(220, 220, 220))
    logo.save(output_path, format="PNG")
    print(f"Generated brand logo at {output_path}")
    return output_path


def resolve_brand_logo(brand_kit: Dict[str, Any], run_dir: Path) -> Path:
    client_logo = Path("logo.png")
    if client_logo.exists():
        destination = run_dir / client_logo.name
        shutil.copy2(client_logo, destination)
        print(f"Copied client logo to {destination}")
        return destination
    return create_brand_logo(brand_kit, run_dir / "brand_logo.png")


def _apply_brand_overlay(image_path: Path, brand_kit: Dict[str, Any], brand_logo_path: Path | None) -> None:
    try:
        image = Image.open(image_path).convert("RGBA")
        draw = ImageDraw.Draw(image)
        palette = brand_kit.get("palette", {})
        bar_color = _hex_to_rgb(palette.get("primary", ""), BRAND["primary_bg"])
        accent = _hex_to_rgb(palette.get("accent", ""), BRAND["accent"])
        width, height = image.size
        bar_height = int(height * 0.18)
        draw.rectangle([0, height - bar_height, width, height], fill=(*bar_color, 235))
        draw.rectangle([0, height - bar_height, int(width * 0.12), height], fill=(*accent, 235))
        brand_name = brand_kit.get("brand_name", "Autohaus")
        tagline = brand_kit.get("tagline", "")
        brand_font = _load_font(int(width * 0.04), variant="bold")
        tagline_font = _load_font(int(width * 0.022), variant="italic")
        draw.text(
            (int(width * 0.14), height - bar_height + 20),
            brand_name,
            font=brand_font,
            fill=(255, 255, 255),
        )
        if tagline:
            draw.text(
                (int(width * 0.14), height - bar_height + 60),
                tagline,
                font=tagline_font,
                fill=(220, 225, 235),
            )
        if brand_logo_path and Path(brand_logo_path).exists():
            logo = Image.open(brand_logo_path).convert("RGBA")
            scale = min(1.0, (width * 0.18) / logo.width, (bar_height - 20) / logo.height)
            new_size = (int(logo.width * scale), int(logo.height * scale))
            logo = logo.resize(new_size, Image.LANCZOS)
            image.paste(logo, (15, height - bar_height + 10), logo)
        image.convert("RGB").save(image_path)
    except Exception as exc:
        print(f"Brand overlay failed: {exc}")


def generate_offer_copy(record: Dict[str, str]) -> Dict[str, Any]:
    base_copy = _default_offer_copy()
    formatted_data = json.dumps(record, ensure_ascii=False, indent=2)
    prompt = (
        f"{OFFER_COPY_PROMPT}\n\n"
        "Hier sind die strukturierten Fahrzeugdaten:\n"
        f"{formatted_data}"
    )
    try:
        response = _text_model().generate_content(prompt, request_options=_request_options())
        json_block = _extract_json_block(response.text or "")
        if not json_block:
            raise ValueError("Keine JSON-Antwort erhalten.")
        payload = json.loads(json_block)
        bullet_points = payload.get("bullet_points") or []
        if isinstance(bullet_points, str):
            bullet_points = [bullet_points]
        sanitized = {
            "headline": str(payload.get("headline") or base_copy["headline"]).strip(),
            "intro": str(payload.get("intro") or base_copy["intro"]).strip(),
            "bullet_points": [
                str(point).lstrip("•- ").strip() for point in bullet_points if str(point).strip()
            ],
            "closing": str(payload.get("closing") or base_copy["closing"]).strip(),
        }
        if not sanitized["bullet_points"]:
            sanitized["bullet_points"] = base_copy["bullet_points"]
        return sanitized
    except Exception as exc:
        print(f"AI offer copy generation failed: {exc}")
        return base_copy


def generate_offer_pdf(
    record: Dict[str, str],
    output_path: Path,
    brand_kit: Dict[str, Any],
    brand_logo_path: Path | None,
    vehicle_image_path: Path | None,
    ai_copy: Dict[str, Any],
    landing_page_path: Path | None = None,
) -> None:
    ensure_directories(output_path.parent)
    c = canvas.Canvas(str(output_path), pagesize=A4)
    width, height = A4

    palette = brand_kit.get("palette", {})
    primary = _hex_to_rgb(palette.get("primary", ""), BRAND["primary_bg"])
    secondary = _hex_to_rgb(palette.get("secondary", ""), BRAND["secondary_bg"])
    accent = _hex_to_rgb(palette.get("accent", ""), BRAND["accent"])
    neutral = _hex_to_rgb(palette.get("neutral", ""), (240, 244, 252))

    primary_highlight = ai_copy.get("bullet_points", [])[0] if ai_copy.get("bullet_points") else None
    remaining_points = ai_copy.get("bullet_points", [])[1:] if len(ai_copy.get("bullet_points", [])) > 1 else []

    margin_x = 20 * mm
    content_width = width - 2 * margin_x

    # Header
    c.setFillColorRGB(*_rgb(primary))
    c.rect(0, height - 80, width, 80, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 26)
    c.drawString(margin_x, height - 45, brand_kit.get("brand_name", "Fahrzeugangebot"))
    if brand_logo_path and Path(brand_logo_path).exists():
        c.drawImage(str(brand_logo_path), width - 180, height - 75, width=140, preserveAspectRatio=True, mask="auto")

    # Hero panel
    hero_height = 190
    hero_y = height - 80 - hero_height - 25
    c.setFillColorRGB(*_rgb(secondary))
    c.roundRect(margin_x, hero_y, content_width, hero_height, 18, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 22)
    c.drawString(margin_x + 22, hero_y + hero_height - 35, record["Model"] or "Modell folgt")

    c.setFont("Helvetica", 13)
    headline_lines = wrap_text(ai_copy.get("headline", ""), max_chars=70)
    head_y = hero_y + hero_height - 60
    for line in headline_lines:
        c.drawString(margin_x + 22, head_y, line)
        head_y -= 14

    c.setFont("Helvetica-Bold", 18)
    c.drawString(margin_x + 22, hero_y + 50, f"Preis: {record['Price'] or 'Auf Anfrage'}")
    c.setFont("Helvetica", 12)
    c.drawString(margin_x + 22, hero_y + 30, f"Laufleistung: {record['Mileage'] or '-'}")
    c.drawString(margin_x + 22, hero_y + 15, f"Erstzulassung: {record['First Registration'] or '-'}")

    if vehicle_image_path and Path(vehicle_image_path).exists():
        c.drawImage(
            str(vehicle_image_path),
            margin_x + content_width - 220,
            hero_y + 10,
            width=200,
            preserveAspectRatio=True,
            mask="auto",
        )

    # CTA box
    c.setFillColorRGB(*_rgb(accent))
    c.roundRect(margin_x + content_width - 200, hero_y - 60, 200, 50, 10, fill=1, stroke=0)
    c.setFillColorRGB(*_rgb(primary))
    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(margin_x + content_width - 100, hero_y - 35, "Jetzt Termin sichern")

    current_y = hero_y - 90

    if primary_highlight:
        c.setFillColorRGB(*_rgb(accent))
        c.roundRect(margin_x, current_y - 70, content_width, 70, 12, fill=1, stroke=0)
        c.setFillColorRGB(*_rgb(primary))
        c.setFont("Helvetica-Bold", 14)
        c.drawString(margin_x + 20, current_y - 25, "Highlight des Angebots")
        c.setFont("Helvetica", 12)
        for idx, line in enumerate(wrap_text(primary_highlight, max_chars=90)):
            c.drawString(margin_x + 20, current_y - 45 - (idx * 14), line)
        current_y -= 90

    # Specs grid
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(margin_x, current_y, "Kernfakten")
    current_y -= 18
    specs = [
        ("Modell", record["Model"] or "TBD"),
        ("Preis", record["Price"] or "Auf Anfrage"),
        ("Laufleistung", record["Mileage"] or "-"),
        ("Erstzulassung", record["First Registration"] or "-"),
    ]
    column_width = (content_width - 20) / 2
    row_height = 34
    for idx, (label, value) in enumerate(specs):
        col = idx % 2
        row = idx // 2
        x_pos = margin_x + col * (column_width + 20)
        y_pos = current_y - row * row_height
        c.setFillColor(colors.HexColor("#7f8da9"))
        c.setFont("Helvetica-Bold", 11)
        c.drawString(x_pos, y_pos, label.upper())
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 12)
        c.drawString(x_pos, y_pos - 14, value)
    rows_used = (len(specs) + 1) // 2
    current_y -= rows_used * row_height + 10

    # Equipment
    c.setFont("Helvetica-Bold", 16)
    c.drawString(margin_x, current_y, "Ausstattung & Details")
    current_y -= 18
    c.setFont("Helvetica", 12)
    for line in wrap_text(record["Equipment"] or "Details folgen.", max_chars=95):
        c.drawString(margin_x, current_y, f"• {line}")
        current_y -= 14
    current_y -= 6

    # KI Story
    c.setFont("Helvetica-Bold", 16)
    c.drawString(margin_x, current_y, "KI-Story")
    current_y -= 20
    c.setFont("Helvetica", 12)
    for line in wrap_text(ai_copy.get("intro", ""), max_chars=95):
        c.drawString(margin_x, current_y, line)
        current_y -= 14
    current_y -= 6

    if remaining_points:
        c.setFont("Helvetica-Bold", 14)
        c.drawString(margin_x, current_y, "Weitere Gründe")
        current_y -= 18
        c.setFont("Helvetica", 12)
        for point in remaining_points:
            for idx, line in enumerate(wrap_text(point, max_chars=90)):
                prefix = "→ " if idx == 0 else "   "
                c.drawString(margin_x, current_y, f"{prefix}{line}")
                current_y -= 14
            current_y -= 4
        current_y -= 6

    c.setFont("Helvetica", 12)
    for line in wrap_text(ai_copy.get("closing", ""), max_chars=95):
        c.drawString(margin_x, current_y, line)
        current_y -= 14

    c.setFont("Helvetica-Bold", 16)
    c.drawString(margin_x, current_y - 10, "Ansprechpartner")
    c.setFont("Helvetica", 12)
    c.drawString(
        margin_x,
        current_y - 26,
        record["Salesperson"] or "Ihr Verkaufsteam freut sich auf Sie.",
    )

    # Landing page preview
    c.showPage()
    c.setFillColorRGB(*_rgb(primary))
    c.rect(0, height - 70, width, 70, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 24)
    c.drawString(margin_x, height - 40, "Landing Page Vorschau")

    c.setFillColorRGB(*_rgb(neutral))
    c.rect(margin_x, height - 140, content_width, 40, fill=1, stroke=0)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(margin_x + 15, height - 115, brand_kit.get("tagline", "Premium Fahrzeugsuche"))

    sections = [
        ("Hero", "Hero-Sektion mit Fahrzeugbild, Preis-Highlight und CTA."),
        ("Highlights", "KI-generierte Nutzenargumente und Ausstattung."),
        ("Kontakt", "Formular & Ansprechpartner für direkte Leads."),
        ("Story", "Storytelling-Abschnitt für Vertrauen & Marke."),
    ]
    box_y = height - 200
    for title_text, desc in sections:
        c.setFillColorRGB(*_rgb(neutral))
        c.roundRect(margin_x, box_y - 70, content_width, 60, 10, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#333333"))
        c.setFont("Helvetica-Bold", 14)
        c.drawString(margin_x + 15, box_y - 40, title_text)
        c.setFont("Helvetica", 11)
        c.drawString(margin_x + 15, box_y - 56, desc)
        box_y -= 80

    if landing_page_path:
        c.setFillColor(colors.HexColor("#666666"))
        c.setFont("Helvetica", 11)
        c.drawString(
            margin_x,
            box_y - 20,
            f"HTML-Datei zur Integration: {landing_page_path.name}",
        )

    c.save()
    print(f"Generated customer PDF at {output_path}")


def generate_landing_page(
    record: Dict[str, str],
    run_dir: Path,
    brand_kit: Dict[str, Any],
    ai_copy: Dict[str, Any],
    brand_logo_path: Path | None,
    vehicle_image_path: Path | None,
) -> Path:
    ensure_directories(run_dir)
    html_path = run_dir / "landing_page.html"
    palette = brand_kit.get("palette", {})
    primary = palette.get("primary", "#162238")
    secondary = palette.get("secondary", "#21365C")
    accent = palette.get("accent", "#F5A623")
    neutral = palette.get("neutral", "#F4F6FC")
    brand_name = brand_kit.get("brand_name", "Autohaus")
    tagline = brand_kit.get("tagline", "Premium Fahrzeuge, sofort verfügbar.")
    hero_image = Path(vehicle_image_path).name if vehicle_image_path and Path(vehicle_image_path).exists() else ""
    logo_image = Path(brand_logo_path).name if brand_logo_path and Path(brand_logo_path).exists() else ""

    highlights = ai_copy.get("bullet_points", [])
    features_html = "".join(
        f"<li><strong>{record['Model'] or 'Fahrzeug'}</strong>: {point}</li>" for point in highlights
    )
    equipment = "<br>".join(wrap_text(record["Equipment"] or "Details folgen.", max_chars=120))

    html = f"""<!doctype html>
<html lang="de">
  <head>
    <meta charset="utf-8">
    <title>{brand_name} – Digitales Fahrzeugangebot</title>
    <style>
      :root {{
        --primary: {primary};
        --secondary: {secondary};
        --accent: {accent};
        --neutral: {neutral};
      }}
      * {{ box-sizing: border-box; }}
      body {{
        margin: 0;
        font-family: 'Helvetica Neue', Arial, sans-serif;
        background: var(--neutral);
        color: #1a1f2b;
      }}
      header {{
        background: var(--primary);
        color: #fff;
        padding: 1.5rem 4vw;
        display: flex;
        align-items: center;
        justify-content: space-between;
      }}
      header img {{
        height: 60px;
      }}
      .hero {{
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
        gap: 2rem;
        padding: 4rem 4vw;
        background: linear-gradient(135deg, var(--primary), var(--secondary));
        color: #fff;
      }}
      .hero img {{
        width: 100%;
        border-radius: 16px;
        box-shadow: 0 20px 60px rgba(0,0,0,0.4);
      }}
      .badge {{
        display: inline-flex;
        align-items: center;
        gap: 0.6rem;
        background: rgba(255,255,255,0.15);
        border-radius: 999px;
        padding: 0.4rem 1.2rem;
        font-size: 0.95rem;
      }}
      .cta {{
        display: inline-block;
        margin-top: 1.2rem;
        background: var(--accent);
        color: var(--primary);
        padding: 0.9rem 1.8rem;
        border-radius: 999px;
        font-weight: 700;
        text-decoration: none;
      }}
      section {{
        padding: 3rem 4vw;
      }}
      .card {{
        background: #fff;
        border-radius: 16px;
        padding: 2rem;
        box-shadow: 0 20px 60px rgba(17,27,48,0.08);
        margin-bottom: 2rem;
      }}
      .features {{
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
        gap: 1.5rem;
      }}
      .features div {{
        background: rgba(22,34,56,0.04);
        border-radius: 12px;
        padding: 1.2rem;
      }}
      .contact {{
        background: var(--primary);
        color: #fff;
        border-radius: 16px;
        padding: 2rem;
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
        gap: 2rem;
        align-items: center;
      }}
      form {{
        display: grid;
        gap: 0.8rem;
      }}
      input, textarea {{
        padding: 0.8rem;
        border-radius: 8px;
        border: none;
        font-size: 1rem;
      }}
      button {{
        background: var(--accent);
        color: var(--primary);
        border: none;
        padding: 0.9rem;
        border-radius: 8px;
        font-size: 1rem;
        font-weight: 700;
        cursor: pointer;
      }}
      footer {{
        text-align: center;
        padding: 2rem;
        color: rgba(255,255,255,0.7);
        background: #0f1726;
      }}
    </style>
  </head>
  <body>
    <header>
      <div>
        <div class="badge">{brand_name}</div>
        <h1>{tagline}</h1>
      </div>
      {"<img src='" + logo_image + "' alt='Logo'>" if logo_image else ""}
    </header>

    <section class="hero">
      <div>
        <p class="badge">{record.get("Model", "Fahrzeug")} • {record.get("First Registration", "EZ unbekannt")}</p>
        <h2>{ai_copy.get("headline", "Premium Angebot")}</h2>
        <p>{ai_copy.get("intro", "")}</p>
        <a class="cta" href="mailto:verkauf@example.com">Jetzt Beratung sichern</a>
      </div>
      {"<img src='" + hero_image + "' alt='Fahrzeug'>" if hero_image else ""}
    </section>

    <section>
      <div class="card">
        <h3>Top-Gründe für dieses Fahrzeug</h3>
        <ul>{features_html or "<li>Wird noch ergänzt.</li>"}</ul>
      </div>
      <div class="features">
        <div>
          <strong>Preis</strong>
          <p>{record.get("Price", "auf Anfrage")}</p>
        </div>
        <div>
          <strong>Laufleistung</strong>
          <p>{record.get("Mileage", "-")}</p>
        </div>
        <div>
          <strong>Ausstattung</strong>
          <p>{equipment}</p>
        </div>
      </div>
    </section>

    <section class="contact">
      <div>
        <h3>Direktkontakt</h3>
        <p>Ihr Ansprechpartner: {record.get("Salesperson", "Unser Verkaufsteam")}</p>
        <p>Telefon: +49 000 000000</p>
        <p>Email: vertrieb@example.com</p>
      </div>
      <form>
        <input type="text" placeholder="Ihr Name">
        <input type="email" placeholder="Ihre E-Mail">
        <textarea rows="4" placeholder="Ihre Nachricht"></textarea>
        <button type="submit">Anfrage senden</button>
      </form>
    </section>

    <footer>© {datetime.now().year} {brand_name}. Alle Rechte vorbehalten.</footer>
  </body>
</html>
"""
    with open(html_path, "w", encoding="utf-8") as file:
        file.write(html)
    print(f"Generated landing page at {html_path}")
    return html_path


def persist_structured_data(record: Dict[str, str], run_dir: Path) -> None:
    json_path = run_dir / "vehicle_info.json"
    with open(json_path, "w", encoding="utf-8") as json_file:
        json.dump(record, json_file, ensure_ascii=False, indent=2)
    print(f"Wrote structured data to {json_path}")

    if not WRITE_XLSX_EXPORT:
        print("Skipping XLSX export (WRITE_XLSX_EXPORT=0).")
        return

    excel_path = run_dir / "vehicle_info.xlsx"
    df = pd.DataFrame([record])
    df.to_excel(excel_path, index=False)
    print(f"Wrote XLSX data to {excel_path}")


def persist_brand_kit(brand_kit: Dict[str, Any], run_dir: Path) -> Path:
    json_path = run_dir / "brand_identity.json"
    with open(json_path, "w", encoding="utf-8") as json_file:
        json.dump(brand_kit, json_file, ensure_ascii=False, indent=2)
    print(f"Saved brand kit to {json_path}")
    return json_path


def generate_social_assets(
    record: Dict[str, str],
    run_dir: Path,
    image_mode: ImageMode,
    brand_kit: Dict[str, Any],
    brand_logo_path: Path | None,
    vehicle_image_path: Path | None,
) -> None:
    effective_mode: ImageMode = "template" if LIGHTWEIGHT_MODE else image_mode
    if LIGHTWEIGHT_MODE and image_mode == "api":
        print("LIGHTWEIGHT_MODE active – falling back to template social assets.")

    if effective_mode == "api":
        generate_social_image_via_api(
            record,
            INSTAGRAM_SIZE,
            run_dir / "instagram_post.jpg",
            "Instagram",
            brand_kit,
            brand_logo_path,
        )
        generate_social_image_via_api(
            record,
            FACEBOOK_SIZE,
            run_dir / "facebook_post.jpg",
            "Facebook",
            brand_kit,
            brand_logo_path,
        )
    else:
        generate_social_image_template(
            record,
            INSTAGRAM_SIZE,
            run_dir / "instagram_post.jpg",
            "Neues Fahrzeug",
            brand_kit,
            brand_logo_path=brand_logo_path,
            vehicle_image_path=vehicle_image_path,
        )
        generate_social_image_template(
            record,
            FACEBOOK_SIZE,
            run_dir / "facebook_post.jpg",
            "Im Angebot",
            brand_kit,
            brand_logo_path=brand_logo_path,
            vehicle_image_path=vehicle_image_path,
        )


def process_pdf_file(pdf_path: str, output_dir: Path = Path(OUTPUT_DIR), image_mode: ImageMode = DEFAULT_IMAGE_MODE) -> Path | None:
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        print(f"⚠️  PDF not found at {pdf_path}")
        return None

    # 1. Extract data (Sequential, fast-ish)
    raw_record = extract_vehicle_info(str(pdf_path))
    if not raw_record:
        print("No data extracted; skipping asset generation.")
        return None

    record = sanitize_record(raw_record)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = output_dir / f"{pdf_path.stem}_{timestamp}"
    ensure_directories(run_dir)

    persist_structured_data(record, run_dir)

    # 2. Parallelize independent AI tasks
    brand_kit = _default_brand_kit()
    brand_logo_path = None
    vehicle_image_path = None
    ai_copy = _default_offer_copy()

    ai_workers = max(1, min(3, MAX_PARALLEL_AI_TASKS))
    with ThreadPoolExecutor(max_workers=ai_workers) as executor:
        future_brand = executor.submit(generate_brand_kit, record)
        future_render = executor.submit(generate_vehicle_render, record, run_dir / "vehicle_render.jpg")
        future_copy = executor.submit(generate_offer_copy, record)

        try:
            brand_kit = future_brand.result()
            persist_brand_kit(brand_kit, run_dir)
            brand_logo_path = resolve_brand_logo(brand_kit, run_dir)
        except Exception as e:
            print(f"Error in brand kit generation: {e}")

        try:
            vehicle_image_path = future_render.result()
        except Exception as e:
            print(f"Error in vehicle render: {e}")

        try:
            ai_copy = future_copy.result()
        except Exception as e:
            print(f"Error in offer copy generation: {e}")

    # 3. Dependent tasks
    landing_page_path = generate_landing_page(
        record,
        run_dir,
        brand_kit,
        ai_copy,
        brand_logo_path,
        vehicle_image_path,
    )

    if LIGHTWEIGHT_MODE:
        generate_social_assets(
            record,
            run_dir,
            image_mode,
            brand_kit,
            brand_logo_path,
            vehicle_image_path,
        )
        generate_offer_pdf(
            record,
            run_dir / "customer_offer.pdf",
            brand_kit,
            brand_logo_path,
            vehicle_image_path,
            ai_copy,
            landing_page_path,
        )
    else:
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(
                    generate_social_assets,
                    record,
                    run_dir,
                    image_mode,
                    brand_kit,
                    brand_logo_path,
                    vehicle_image_path,
                ),
                executor.submit(
                    generate_offer_pdf,
                    record,
                    run_dir / "customer_offer.pdf",
                    brand_kit,
                    brand_logo_path,
                    vehicle_image_path,
                    ai_copy,
                    landing_page_path,
                ),
            ]
            for future in as_completed(futures):
                future.result()

    return run_dir


def process_folder(folder_path: str, output_dir: Path = Path(OUTPUT_DIR), image_mode: ImageMode = DEFAULT_IMAGE_MODE) -> None:
    pdf_files = sorted(
        Path(folder_path).glob("*.pdf"),
        key=lambda p: p.stat().st_mtime,
    )
    if not pdf_files:
        print("No PDF files found to process.")
        return

    for pdf_file in pdf_files:
        print(f"\n📄 Processing {pdf_file.name}")
        process_pdf_file(pdf_file, output_dir=output_dir, image_mode=image_mode)


def watch_folder(folder_path: str, interval_seconds: int = 5, image_mode: ImageMode = DEFAULT_IMAGE_MODE) -> None:
    folder = Path(folder_path)
    ensure_directories(folder)
    seen: set[Path] = set(folder.glob("*.pdf"))
    print(f"Watching '{folder}' for new PDFs. Press Ctrl+C to stop.")
    try:
        while True:
            current = set(folder.glob("*.pdf"))
            new_files = current - seen
            for pdf_file in sorted(new_files, key=lambda p: p.stat().st_mtime):
                print(f"\n📥 New PDF detected: {pdf_file.name}")
                process_pdf_file(pdf_file, image_mode=image_mode)
            seen = current
            time.sleep(interval_seconds)
    except KeyboardInterrupt:
        print("Stopped watching for new PDFs.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Automate car-offer extraction and asset generation.")
    parser.add_argument("--pdf", help="Process a single PDF file.")
    parser.add_argument("--folder", default=INCOMING_DIR, help="Process all PDFs in this folder (default: incoming_pdfs).")
    parser.add_argument("--watch", action="store_true", help="Continuously watch the folder for new PDFs.")
    parser.add_argument("--output", default=OUTPUT_DIR, help="Directory where generated assets are stored.")
    parser.add_argument("--interval", type=int, default=5, help="Polling interval (seconds) when watching a folder.")
    parser.add_argument(
        "--image-mode",
        choices=["template", "api"],
        default=DEFAULT_IMAGE_MODE,
        help="Choose how social images are generated (default: template).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    ensure_directories(args.folder, args.output)

    if args.watch:
        watch_folder(args.folder, interval_seconds=args.interval, image_mode=args.image_mode)
        return

    if args.pdf:
        process_pdf_file(args.pdf, output_dir=Path(args.output), image_mode=args.image_mode)
        return

    process_folder(args.folder, output_dir=Path(args.output), image_mode=args.image_mode)


if __name__ == "__main__":
    main()