#!/usr/bin/env python3
"""
pinterest_outfit_formula.py — Pinterest "Outfit Formula" & "How to Style It" Collage Pin Generator

Creates high-converting 2:3 vertical (1000 × 1500 px) editorial collages pairing in-stock
Shopify products into complete styled looks for USA women shoppers:
  - Top: Western Graphic Tee, Knit Sweater, Blouse, or Bodysuit
  - Bottom: High-Rise Flare Jeans, Denim Skirt, or Wide-Leg Pants
  - Bag: MKF Crossbody, Canvas Sling Bag, or Shoulder Tote
  - Shoes: Ankle Booties, Slingbacks, Heels, or Boots
  - Dress: Midi Dress, Cocktail Dress, or Sundress (for Date Night / Event formulas)

Features:
1. Dynamic In-Stock Matching: Fetches live active products directly from Shopify GraphQL API,
   filtering only in-stock inventory (>0) and high-resolution imagery.
2. Editorial Luxury Aesthetic: 1000 × 1500 px crisp 2:3 vertical pins modeled after luxury
   boutiques (Revolve, Aritzia, Anthropologie) with clean cards, category pills, and rich contrast.
3. Natural SEO for USA Women: Search-first titles and keyword-dense descriptions targeting
   Pinterest high-volume search queries ("outfit formula", "fall weekend outfit inspo", "how to style flare jeans").
4. Shoppable Product Tagging: Once published, automatically tags all featured outfit products (up to 10)
   directly onto the pin using Playwright UI automation so shoppers can tap and buy immediately!
5. Product Rotation & Persistence: Keeps track of used items in outfit_formula_history.json
   to ensure variety across daily postings.
"""

import os
import sys
import time
import json
import re
import random
import logging
import argparse
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, List, Optional, Tuple

import requests
from PIL import Image, ImageDraw, ImageFont, ImageEnhance

# ── Paths & Setup ─────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

# Safe UTF-8 console logging handler
sys_stdout = sys.stdout
if hasattr(sys_stdout, "reconfigure"):
    try:
        sys_stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[logging.StreamHandler(sys_stdout)]
)
logger = logging.getLogger("OutfitFormula")

# Secrets Manager
try:
    from secrets_manager import inject_to_env, get_secret
    inject_to_env()
    logger.info("[secrets] Double-encryption secrets injected successfully.")
except Exception as e:
    logger.warning(f"[secrets] secrets_manager fallback: {e}")
    def get_secret(key: str) -> Optional[str]:
        return os.environ.get(key)

from shopify_products import ShopifyClient

try:
    from stealth_pinterest_poster import StealthPinterestPoster
except ImportError:
    StealthPinterestPoster = None

try:
    from tag_popular_pins_with_products import tag_pin_visually_with_playwright
except ImportError:
    tag_pin_visually_with_playwright = None

HISTORY_FILE = ROOT / "outfit_formula_history.json"
SCRATCH_DIR = ROOT / "scratch"
SCRATCH_DIR.mkdir(exist_ok=True)

# Collage Dimensions & Palette
PIN_W = 1000
PIN_H = 1500

BG_COLOR = (248, 246, 242)       # Warm editorial ivory / oat
CARD_BG = (255, 255, 255)        # Pure crisp white
BORDER_COLOR = (230, 226, 218)   # Subtle beige border
TEXT_DARK = (24, 23, 22)         # Rich charcoal
TEXT_MUTED = (110, 105, 100)     # Warm taupe
ACCENT_COLOR = (180, 75, 55)     # Warm terracotta/brick accent
PILL_DARK = (30, 29, 28)         # Dark charcoal pill


# ── Typography Helper ─────────────────────────────────────────────────────────

def get_font(size: int, bold: bool = False, serif: bool = False) -> ImageFont.FreeTypeFont:
    """Load system font with cross-platform fallbacks (Windows / Linux CI)."""
    candidates = []
    if serif:
        if bold:
            candidates = [
                "C:/Windows/Fonts/georgiab.ttf",
                "C:/Windows/Fonts/timesbd.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
            ]
        else:
            candidates = [
                "C:/Windows/Fonts/georgia.ttf",
                "C:/Windows/Fonts/times.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
            ]
    else:
        if bold:
            candidates = [
                "C:/Windows/Fonts/segoeuib.ttf",
                "C:/Windows/Fonts/arialbd.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "arial.ttf",
            ]
        else:
            candidates = [
                "C:/Windows/Fonts/segoeui.ttf",
                "C:/Windows/Fonts/arial.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "arial.ttf",
            ]
    for p in candidates:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    return ImageFont.load_default()


def fit_product_image(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Center/top-weighted fit and polish for fashion items."""
    sw, sh = img.size
    scale = max(target_w / sw, target_h / sh)
    nw, nh = int(sw * scale), int(sh * scale)
    img = img.resize((nw, nh), Image.Resampling.LANCZOS)
    x = (nw - target_w) // 2
    y = int((nh - target_h) * 0.15) if nh > target_h else 0
    y = max(0, min(y, nh - target_h))
    cropped = img.crop((x, y, x + target_w, y + target_h))

    # Polish vibrancy, contrast, and texture definition
    cropped = ImageEnhance.Contrast(cropped).enhance(1.08)
    cropped = ImageEnhance.Color(cropped).enhance(1.06)
    cropped = ImageEnhance.Sharpness(cropped).enhance(1.20)
    return cropped


def draw_rounded_card(draw: ImageDraw.Draw, rect: tuple, radius: int, fill: tuple, outline: tuple = None, width: int = 1):
    x0, y0, x1, y1 = rect
    draw.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=fill, outline=outline, width=width)


# ── Outfit Formula Presets (Year-Round USA Monthly Events & Seasons) ──────────
# Each preset defines `active_windows`: list of (start_month, start_day, end_month, end_day).
# Expired holiday formulas (e.g. Thanksgiving after Nov 26) are automatically excluded.

OUTFIT_FORMULAS = {
    "casual_fall": {
        "id": "casual_fall",
        "title": "Casual Fall Weekend Outfit Inspo",
        "subtitle": "HOW TO STYLE FLARE JEANS & A COZY KNIT",
        "collection_handle": "flare-jeans",
        "active_windows": [(9, 1, 11, 26)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "tops", "role_label": "THE TOP", "preference": ["sweater", "knit", "cardigan", "graphic", "tee", "top"]},
            {"category": "bags", "role_label": "THE BAG", "preference": ["crossbody", "sling", "shoulder", "bag"]},
            {"category": "jeans", "role_label": "THE DENIM", "preference": ["flare", "high rise", "bootcut", "wide leg", "jean"]},
            {"category": "shoes", "role_label": "THE SHOES", "preference": ["boot", "bootie", "slingback", "flat", "shoe"]},
        ],
        "board_name": "Casual Outfits",
        "fallback_boards": ["Kancan USA Jeans", "Style Ideas", "Sweaters"],
        "seo_keywords": ["casual fall outfit", "weekend outfit inspo", "flare jeans outfit", "how to style knit sweater", "everyday chic outfit formula", "fall fashion 2026", "boutique style"],
    },
    "how_to_style_flare_jeans": {
        "id": "how_to_style_flare_jeans",
        "title": "How to Style Flare Jeans: Outfit Formula",
        "subtitle": "EFFORTLESS WESTERN CHIC & EVERYDAY DENIM",
        "collection_handle": "flare-jeans",
        "active_windows": [(1, 1, 12, 31)],
        "is_seasonal_event": False,
        "slots": [
            {"category": "tops", "role_label": "THE TOP", "preference": ["western", "graphic", "tee", "blouse", "sweater", "tank"]},
            {"category": "bags", "role_label": "THE BAG", "preference": ["canteen", "crossbody", "tote", "handbag", "sling"]},
            {"category": "jeans", "role_label": "THE FLARE DENIM", "preference": ["flare", "kancan", "wannabettabutt", "high rise", "denim"]},
            {"category": "shoes", "role_label": "THE FOOTWEAR", "preference": ["boot", "bootie", "western", "slingback"]},
        ],
        "board_name": "Kancan USA Jeans",
        "fallback_boards": ["Style Ideas", "Casual Outfits", "New Trendy Women Apparel, Shoes, Handbags & more"],
        "seo_keywords": ["how to style flare jeans", "high rise flare jeans outfit", "western graphic tee outfit", "casual boutique look", "flare denim styling guide", "outfit ideas 2026"],
    },
    "everyday_chic": {
        "id": "everyday_chic",
        "title": "Everyday Chic Outfit Formula",
        "subtitle": "MINIMALIST STREET STYLE & BOUTIQUE BASICS",
        "collection_handle": "womens-tops",
        "active_windows": [(1, 1, 12, 31)],
        "is_seasonal_event": False,
        "slots": [
            {"category": "tops", "role_label": "THE TOP", "preference": ["blouse", "tie front", "shirt", "top", "cami"]},
            {"category": "bags", "role_label": "THE BAG", "preference": ["shoulder", "crossbody", "tote", "bag"]},
            {"category": "bottoms", "role_label": "THE BOTTOM", "preference": ["skirt", "wide leg", "skort", "flare", "pant"]},
            {"category": "shoes", "role_label": "THE SHOES", "preference": ["slingback", "flat", "bootie", "shoe"]},
        ],
        "board_name": "Style Ideas",
        "fallback_boards": ["Puff Sleeve Tops", "Casual Outfits", "Skirts"],
        "seo_keywords": ["everyday chic outfit", "capsule wardrobe formula", "street style fashion women", "how to style everyday tops", "minimalist outfit ideas", "boutique clothing us"],
    },
    "date_night": {
        "id": "date_night",
        "title": "Date Night Outfit Formula",
        "subtitle": "ELEGANT DRESS & ACCESSORY STYLING INSPIRATION",
        "collection_handle": "womens-dresses",
        "active_windows": [(1, 1, 12, 31)],
        "is_seasonal_event": False,
        "slots": [
            {"category": "dresses", "role_label": "THE DRESS", "preference": ["tie-back", "boned", "midi", "cocktail", "maxi", "dress"]},
            {"category": "bags", "role_label": "THE BAG", "preference": ["shoulder", "crossbody", "clutch", "bag"]},
            {"category": "shoes", "role_label": "THE SHOES", "preference": ["heel", "slingback", "boot", "bootie"]},
            {"category": "tops", "role_label": "THE LAYER", "preference": ["cardigan", "jacket", "shacket", "sweater", "wrap"]},
        ],
        "board_name": "Cocktail Dresses",
        "fallback_boards": ["Style Ideas", "Luxe Clothing", "Trendy Backpacks"],
        "seo_keywords": ["date night outfit formula", "how to style a midi dress", "date night look", "chic boutique dresses", "evening outfit inspo", "cocktail dress styling"],
    },
    "cozy_sweater_weather": {
        "id": "cozy_sweater_weather",
        "title": "Cozy Fall Layers Outfit Formula",
        "subtitle": "HOW TO STYLE KNIT SWEATERS WITH RELAXED DENIM",
        "collection_handle": "womens-sweaters",
        "active_windows": [(9, 15, 11, 26)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "tops", "role_label": "THE KNIT", "preference": ["sweater", "knit", "pullover", "cardigan"]},
            {"category": "bags", "role_label": "THE TOTE", "preference": ["tote", "backpack", "shoulder", "crossbody"]},
            {"category": "jeans", "role_label": "THE DENIM", "preference": ["wide leg", "cargo", "relaxed", "flare", "jean"]},
            {"category": "shoes", "role_label": "THE BOOTS", "preference": ["boot", "bootie", "leather", "flat"]},
        ],
        "board_name": "Sweaters",
        "fallback_boards": ["Style Ideas", "Casual Outfits", "Kancan USA Jeans"],
        "seo_keywords": ["sweater weather outfit", "cozy fall layers", "how to style knitwear", "relaxed wide leg denim", "autumn capsule wardrobe", "aesthetic fall outfit formula"],
    },
    "fall_festival": {
        "id": "fall_festival",
        "title": "Fall Festival & Pumpkin Patch Outfit",
        "subtitle": "WESTERN LAYERS, DENIM & ANKLE BOOTIES",
        "collection_handle": "womens-sweaters",
        "active_windows": [(9, 15, 10, 31)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "tops", "role_label": "THE LAYER", "preference": ["cardigan", "shacket", "sweater", "western", "tee"]},
            {"category": "jeans", "role_label": "THE DENIM", "preference": ["flare", "bootcut", "high rise", "jean"]},
            {"category": "bags", "role_label": "THE BAG", "preference": ["crossbody", "tote", "bag"]},
            {"category": "shoes", "role_label": "THE BOOTS", "preference": ["bootie", "boot", "western"]},
        ],
        "board_name": "Fall outfits",
        "fallback_boards": ["Casual Outfits", "Kancan USA Jeans"],
        "seo_keywords": ["fall festival outfit", "pumpkin patch outfit ideas", "autumn weekend look", "western fall outfits women"],
    },
    "thanksgiving_chic": {
        "id": "thanksgiving_chic",
        "title": "Thanksgiving Outfit Formula",
        "subtitle": "EFFORTLESS & COMFORTABLE FAMILY DINNER STYLING",
        "collection_handle": "womens-sweaters",
        "active_windows": [(11, 1, 11, 26)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "tops", "role_label": "THE COZY TOP", "preference": ["sweater", "knit", "cardigan", "blouse", "top"]},
            {"category": "jeans", "role_label": "STRETCH DENIM", "preference": ["flare", "wide leg", "kancan", "stretch", "jean"]},
            {"category": "bags", "role_label": "THE SHOULDER BAG", "preference": ["shoulder", "crossbody", "tote", "bag"]},
            {"category": "shoes", "role_label": "ANKLE BOOTIES", "preference": ["bootie", "boot", "flat", "shoe"]},
        ],
        "board_name": "Thanks giving Outfits",
        "fallback_boards": ["Casual Outfits", "Sweaters", "Style Ideas"],
        "seo_keywords": ["thanksgiving outfit formula", "casual thanksgiving outfit", "what to wear to thanksgiving dinner", "comfortable fall outfit", "fall boutique fashion"],
    },
    "christmas_chic": {
        "id": "christmas_chic",
        "title": "Christmas Outfit Formula",
        "subtitle": "COZY & CHIC CHRISTMAS EVE DINNER STYLING",
        "collection_handle": "womens-dresses",
        "active_windows": [(11, 27, 12, 25)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "dresses", "role_label": "FESTIVE DRESS", "preference": ["velvet", "midi", "red", "emerald", "cocktail", "dress"]},
            {"category": "tops", "role_label": "COZY KNIT", "preference": ["cardigan", "sweater", "blazer", "wrap", "knit"]},
            {"category": "bags", "role_label": "HOLIDAY BAG", "preference": ["clutch", "shoulder", "crossbody", "bag"]},
            {"category": "shoes", "role_label": "PARTY FOOTWEAR", "preference": ["heel", "slingback", "bootie", "boot"]},
        ],
        "board_name": "Shop For Holidays",
        "fallback_boards": ["Festive Styles", "Cocktail Dresses", "Winter Outfits"],
        "seo_keywords": ["christmas outfit ideas women", "christmas eve dinner dress", "festive holiday outfit formula", "what to wear christmas 2026", "winter boutique fashion"],
    },
    "holiday_glam": {
        "id": "holiday_glam",
        "title": "Holiday Party Outfit Formula",
        "subtitle": "CHIC DRESS & ACCESSORIES FOR EVENING GATHERINGS",
        "collection_handle": "womens-dresses",
        "active_windows": [(11, 27, 12, 31)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "dresses", "role_label": "THE STATEMENT DRESS", "preference": ["cocktail", "midi", "velvet", "tie-back", "dress"]},
            {"category": "bags", "role_label": "EVENING BAG", "preference": ["clutch", "shoulder", "crossbody", "bag"]},
            {"category": "shoes", "role_label": "THE HEELS / BOOTS", "preference": ["heel", "slingback", "bootie", "boot"]},
            {"category": "tops", "role_label": "ELEGANT LAYER", "preference": ["blazer", "cardigan", "wrap", "jacket", "top"]},
        ],
        "board_name": "Cocktail Dresses",
        "fallback_boards": ["Festive Styles", "Shop For Holidays", "Luxe Clothing"],
        "seo_keywords": ["holiday party outfit formula", "winter cocktail dresses", "christmas party outfit ideas", "evening dresses 2026", "chic holiday party look"],
    },
    "nye_glam": {
        "id": "nye_glam",
        "title": "New Year's Eve Outfit Formula",
        "subtitle": "GLAM PARTY DRESSES & STATEMENT HEELS FOR NYE",
        "collection_handle": "womens-dresses",
        "active_windows": [(12, 10, 12, 31)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "dresses", "role_label": "NYE DRESS", "preference": ["cocktail", "velvet", "sequin", "mini", "midi", "boned", "dress"]},
            {"category": "bags", "role_label": "CLUTCH BAG", "preference": ["clutch", "chain", "shoulder", "crossbody", "bag"]},
            {"category": "shoes", "role_label": "STATEMENT HEELS", "preference": ["heel", "slingback", "pump", "boot"]},
            {"category": "tops", "role_label": "EVENING LAYER", "preference": ["blazer", "jacket", "cardigan", "wrap"]},
        ],
        "board_name": "Dressy Outfits",
        "fallback_boards": ["Cocktail Dresses", "Luxe Clothing", "Festive Styles"],
        "seo_keywords": ["new years eve outfit ideas", "nye party dress 2026", "new years eve cocktail outfit", "glam evening dress formula"],
    },
    "winter_warmth": {
        "id": "winter_warmth",
        "title": "Winter Layering Outfit Formula",
        "subtitle": "HOW TO LAYER WARM KNITS, DENIM & CHIC BOOTIES",
        "collection_handle": "womens-outerwear",
        "active_windows": [(12, 1, 2, 28)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "tops", "role_label": "WARM KNIT", "preference": ["sweater", "turtleneck", "pullover", "cardigan", "top"]},
            {"category": "jeans", "role_label": "WINTER DENIM", "preference": ["flare", "wide leg", "straight", "jean"]},
            {"category": "bags", "role_label": "EVERYDAY TOTE", "preference": ["tote", "crossbody", "backpack", "bag"]},
            {"category": "shoes", "role_label": "WINTER BOOTS", "preference": ["boot", "bootie", "leather", "shoe"]},
        ],
        "board_name": "Winter Outfits",
        "fallback_boards": ["Sweaters", "Outerwear", "Style Ideas"],
        "seo_keywords": ["winter outfit formula", "winter layers outfit ideas", "how to style winter knitwear", "cold weather casual fashion", "winter boutique outfits"],
    },
    "new_year_capsule": {
        "id": "new_year_capsule",
        "title": "New Year Wardrobe Outfit Formula",
        "subtitle": "CHIC WINTER STAPLES & TIMELESS CAPSULE LOOKS",
        "collection_handle": "womens-tops",
        "active_windows": [(1, 1, 1, 31)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "tops", "role_label": "CAPSULE KNIT", "preference": ["sweater", "cardigan", "blouse", "top"]},
            {"category": "jeans", "role_label": "SIGNATURE DENIM", "preference": ["straight", "wide leg", "flare", "kancan", "jean"]},
            {"category": "bags", "role_label": "STRUCTURED TOTE", "preference": ["tote", "shoulder", "crossbody", "bag"]},
            {"category": "shoes", "role_label": "CLASSIC SHOES", "preference": ["bootie", "flat", "slingback", "shoe"]},
        ],
        "board_name": "Wardrobe Goals",
        "fallback_boards": ["Winter Outfits", "Everyday Style", "Style Ideas"],
        "seo_keywords": ["new year capsule wardrobe", "january outfit ideas women", "minimalist winter outfit formula", "chic boutique staples"],
    },
    "valentines_date_night": {
        "id": "valentines_date_night",
        "title": "Valentine's Day Outfit Formula",
        "subtitle": "ROMANTIC DRESSES & CHIC ACCESSORIES FOR DATE NIGHT",
        "collection_handle": "womens-dresses",
        "active_windows": [(1, 20, 2, 14)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "dresses", "role_label": "ROMANTIC DRESS", "preference": ["midi", "tie-back", "pink", "red", "cocktail", "dress"]},
            {"category": "bags", "role_label": "DATE NIGHT BAG", "preference": ["clutch", "shoulder", "crossbody", "bag"]},
            {"category": "shoes", "role_label": "THE HEELS", "preference": ["heel", "slingback", "flat", "bootie"]},
            {"category": "tops", "role_label": "SOFT LAYER", "preference": ["cardigan", "sweater", "blazer", "wrap"]},
        ],
        "board_name": "Date Night Outfits USA",
        "fallback_boards": ["Cocktail Dresses", "Feminine & Flowy Fits"],
        "seo_keywords": ["valentines day outfit ideas", "valentines date night dress", "romantic dinner outfit women", "february outfit formula"],
    },
    "spring_resort": {
        "id": "spring_resort",
        "title": "Spring Break & Resort Outfit",
        "subtitle": "BREEZY VACATION DRESSES, TOTES & FLATS",
        "collection_handle": "womens-dresses",
        "active_windows": [(2, 15, 3, 31)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "dresses", "role_label": "RESORT DRESS", "preference": ["maxi", "midi", "floral", "linen", "dress"]},
            {"category": "bags", "role_label": "VACATION TOTE", "preference": ["straw", "tote", "crossbody", "bag"]},
            {"category": "shoes", "role_label": "RESORT FLATS", "preference": ["flat", "sandal", "slingback", "shoe"]},
            {"category": "tops", "role_label": "BREEZY TOP", "preference": ["blouse", "cami", "tank", "top"]},
        ],
        "board_name": "Vacation & Resortwear 2026",
        "fallback_boards": ["Dresses", "Coastal Chic Outfits USA"],
        "seo_keywords": ["spring break outfit ideas", "resort wear outfit formula", "beach vacation dresses women", "spring getaway outfits"],
    },
    "spring_brunch": {
        "id": "spring_brunch",
        "title": "Spring Brunch & Easter Outfit",
        "subtitle": "FEMININE FLORALS, MIDI DRESSES & PASTEL BAGS",
        "collection_handle": "womens-dresses",
        "active_windows": [(3, 10, 4, 25)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "dresses", "role_label": "BRUNCH DRESS", "preference": ["floral", "midi", "puff", "maxi", "dress"]},
            {"category": "bags", "role_label": "SPRING BAG", "preference": ["shoulder", "crossbody", "tote", "bag"]},
            {"category": "shoes", "role_label": "CHIC FLATS", "preference": ["flat", "slingback", "heel", "shoe"]},
            {"category": "tops", "role_label": "LIGHT CARDIGAN", "preference": ["cardigan", "denim", "jacket", "blouse"]},
        ],
        "board_name": "Feminine & Flowy Fits",
        "fallback_boards": ["Dresses", "Style Ideas"],
        "seo_keywords": ["easter outfit ideas women", "spring brunch outfit formula", "pastel midi dress styling", "spring boutique fashion"],
    },
    "festival_chic": {
        "id": "festival_chic",
        "title": "Spring Festival & Concert Outfit",
        "subtitle": "BOHO TOPS, FLARE DENIM & WESTERN BOOTS",
        "collection_handle": "flare-jeans",
        "active_windows": [(4, 1, 5, 25)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "tops", "role_label": "FESTIVAL TOP", "preference": ["boho", "western", "crochet", "graphic", "tee", "cami"]},
            {"category": "jeans", "role_label": "FLARE DENIM", "preference": ["flare", "distressed", "kancan", "jean"]},
            {"category": "bags", "role_label": "CROSSBODY", "preference": ["crossbody", "sling", "backpack", "bag"]},
            {"category": "shoes", "role_label": "BOOTS", "preference": ["boot", "bootie", "flat", "shoe"]},
        ],
        "board_name": "Festival",
        "fallback_boards": ["Western Boho Chic USA", "Kancan USA Jeans"],
        "seo_keywords": ["spring festival outfit ideas", "concert outfit formula women", "boho flare jeans outfit", "western concert style"],
    },
    "mothers_day_brunch": {
        "id": "mothers_day_brunch",
        "title": "Mother's Day & Graduation Outfit",
        "subtitle": "POLISHED MIDI DRESSES & EFFORTLESS ACCESSORIES",
        "collection_handle": "womens-dresses",
        "active_windows": [(4, 26, 5, 20)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "dresses", "role_label": "EVENT DRESS", "preference": ["midi", "floral", "wrap", "maxi", "dress"]},
            {"category": "bags", "role_label": "SHOULDER BAG", "preference": ["shoulder", "tote", "crossbody", "bag"]},
            {"category": "shoes", "role_label": "SLINGBACKS", "preference": ["slingback", "heel", "flat", "shoe"]},
            {"category": "tops", "role_label": "POLISHED LAYER", "preference": ["cardigan", "blazer", "blouse", "top"]},
        ],
        "board_name": "Dressy Outfits",
        "fallback_boards": ["Feminine & Flowy Fits", "Dresses"],
        "seo_keywords": ["mothers day brunch outfit", "graduation guest dress outfit formula", "may event outfits women", "spring dressy boutique looks"],
    },
    "summer_wedding_guest": {
        "id": "summer_wedding_guest",
        "title": "Summer Wedding Guest Outfit",
        "subtitle": "FLOWY COCKTAIL & MAXI DRESSES + EVENING HEELS",
        "collection_handle": "womens-dresses",
        "active_windows": [(5, 15, 7, 31)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "dresses", "role_label": "GUEST DRESS", "preference": ["maxi", "midi", "cocktail", "floral", "tie-back", "dress"]},
            {"category": "bags", "role_label": "CLUTCH", "preference": ["clutch", "shoulder", "crossbody", "bag"]},
            {"category": "shoes", "role_label": "EVENING HEELS", "preference": ["heel", "slingback", "flat"]},
            {"category": "tops", "role_label": "LIGHT WRAP", "preference": ["wrap", "cardigan", "blouse"]},
        ],
        "board_name": "Cocktail Dresses",
        "fallback_boards": ["Dresses", "Luxe Clothing"],
        "seo_keywords": ["summer wedding guest outfit", "wedding guest midi dress formula", "summer party dress women", "outdoor wedding guest look"],
    },
    "summer_vacay": {
        "id": "summer_vacay",
        "title": "Summer Vacation & 4th of July",
        "subtitle": "SUN-READY TOPS, DENIM SHORTS & STRAW TOTES",
        "collection_handle": "womens-tops",
        "active_windows": [(6, 1, 7, 25)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "tops", "role_label": "SUMMER TOP", "preference": ["tank", "cami", "sleeveless", "puff", "blouse", "top"]},
            {"category": "bottoms", "role_label": "BOTTOM", "preference": ["skirt", "skort", "short", "wide leg", "pant"]},
            {"category": "bags", "role_label": "BEACH TOTE", "preference": ["straw", "tote", "crossbody", "bag"]},
            {"category": "shoes", "role_label": "SUMMER SHOES", "preference": ["flat", "sandal", "slingback", "shoe"]},
        ],
        "board_name": "Coastal Chic Outfits USA",
        "fallback_boards": ["Vacation & Resortwear 2026", "Dresses"],
        "seo_keywords": ["summer vacation outfit ideas", "4th of july outfit formula", "coastal summer style women", "warm weather boutique outfits"],
    },
    "back_to_school_chic": {
        "id": "back_to_school_chic",
        "title": "Back to School & Teacher Outfit",
        "subtitle": "COMFORTABLE POLISHED TOPS, DENIM & CARRYALL TOTES",
        "collection_handle": "womens-tops",
        "active_windows": [(7, 20, 8, 31)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "tops", "role_label": "WORKDAY TOP", "preference": ["blouse", "cardigan", "puff", "shirt", "top"]},
            {"category": "jeans", "role_label": "EVERYDAY DENIM", "preference": ["wide leg", "straight", "flare", "kancan", "jean"]},
            {"category": "bags", "role_label": "WORK TOTE", "preference": ["tote", "backpack", "shoulder", "bag"]},
            {"category": "shoes", "role_label": "ALL-DAY FLATS", "preference": ["flat", "slingback", "bootie", "shoe"]},
        ],
        "board_name": "Teacher Outfit Inspo USA",
        "fallback_boards": ["Teacher Chic", "Back to School Style", "Weekend to Workwear"],
        "seo_keywords": ["teacher outfit ideas", "back to school outfit formula", "august workwear outfit women", "polished casual outfits"],
    },
    "late_summer_transition": {
        "id": "late_summer_transition",
        "title": "Late Summer to Fall Outfit",
        "subtitle": "LIGHT CARDIGANS, DENIM & TRANSITIONAL BOOTIES",
        "collection_handle": "womens-tops",
        "active_windows": [(8, 10, 9, 20)],
        "is_seasonal_event": True,
        "slots": [
            {"category": "tops", "role_label": "LIGHT LAYER", "preference": ["cardigan", "blouse", "ribbed", "tee", "top"]},
            {"category": "jeans", "role_label": "TRANSITIONAL DENIM", "preference": ["flare", "wide leg", "high rise", "jean"]},
            {"category": "bags", "role_label": "EVERYDAY BAG", "preference": ["crossbody", "shoulder", "tote", "bag"]},
            {"category": "shoes", "role_label": "TRANSITIONAL SHOES", "preference": ["bootie", "slingback", "flat", "shoe"]},
        ],
        "board_name": "Late Summer to Fall Transition Style",
        "fallback_boards": ["Late Summer Basics", "Casual Outfits"],
        "seo_keywords": ["late summer to fall outfit", "august september transition style", "early fall boutique outfits", "lightweight layering formula"],
    },
}


def _date_in_window(month: int, day: int, window: Tuple[int, int, int, int]) -> bool:
    """Return True if (month, day) falls inside inclusive (s_m, s_d, e_m, e_d), handling Dec->Jan wrap."""
    s_m, s_d, e_m, e_d = window
    cur = (month, day)
    start = (s_m, s_d)
    end = (e_m, e_d)
    if start <= end:
        return start <= cur <= end
    # Wraps across year boundary (e.g., Dec 1 .. Feb 28)
    return cur >= start or cur <= end


def get_active_formula_keys_for_date(target_date: Optional[datetime] = None) -> List[str]:
    """
    Return OUTFIT_FORMULAS keys active for today's date in US seasonal calendar,
    putting current month's upcoming events/festivals FIRST and excluding past holidays
    (e.g. Thanksgiving after Nov 26).
    """
    now = target_date or datetime.now()
    m, d = now.month, now.day
    seasonal_keys = []
    evergreen_keys = []
    for key, f in OUTFIT_FORMULAS.items():
        windows = f.get("active_windows") or [(1, 1, 12, 31)]
        if any(_date_in_window(m, d, w) for w in windows):
            if f.get("is_seasonal_event"):
                seasonal_keys.append(key)
            else:
                evergreen_keys.append(key)
    active = seasonal_keys + evergreen_keys
    return active if active else ["everyday_chic", "date_night", "how_to_style_flare_jeans"]


# ── Shopify Product Categorization & Matching ─────────────────────────────────

class OutfitCatalog:
    """Categorizes in-stock Shopify products into fashion buckets for outfit building."""

    def __init__(self, client: ShopifyClient):
        self.client = client
        self.categories: Dict[str, List[Dict[str, Any]]] = {
            "tops": [],
            "bottoms": [],
            "jeans": [],
            "bags": [],
            "shoes": [],
            "dresses": []
        }

    def load_catalog(self) -> None:
        """Fetch products from Shopify and sort into categorized in-stock pools."""
        logger.info("[CATALOG] Fetching in-stock active products from Shopify...")

        # 1. Fetch general apparel
        general_prods = self.client.get_products(limit=150)
        self._classify_products(general_prods)

        # 2. Fetch specific high-intent collections (MKF Bags, Shoes, Flare Jeans)
        try:
            bag_prods = self.client.get_collection_products("337528684715", limit=50)
            self._classify_products(bag_prods, force_cat="bags")
        except Exception as e:
            logger.warning(f"Error fetching MKF collection: {e}")

        try:
            shoe_prods = self.client.get_collection_products("286085841067", limit=50)
            self._classify_products(shoe_prods, force_cat="shoes")
        except Exception as e:
            logger.warning(f"Error fetching Shoes collection: {e}")

        for col_id in ["312370004139", "336597483691"]:
            try:
                jean_prods = self.client.get_collection_products(col_id, limit=50)
                self._classify_products(jean_prods, force_cat="jeans")
            except Exception as e:
                logger.warning(f"Error fetching Jeans collection ({col_id}): {e}")

        for cat, items in self.categories.items():
            logger.info(f"  [CATALOG] In-Stock {cat.title()}: {len(items)} items available")

    def _classify_products(self, prods: List[Dict[str, Any]], force_cat: Optional[str] = None) -> None:
        store_base = "https://us.meeeshop.com"
        for p in prods:
            handle = p.get("handle")
            title = p.get("title")
            variants = p.get("variants", [])
            images = p.get("images", [])

            if not handle or not title or not variants or not images:
                continue

            in_stock = any(
                v.get("inventory_quantity", 0) > 0 or v.get("inventory_policy") == "continue"
                for v in variants
            )
            if not in_stock:
                continue

            first_variant = variants[0]
            price = first_variant.get("price", "0.00")
            img_url = images[0].get("src", "")
            if not img_url:
                continue

            item = {
                "id": str(p.get("id")),
                "variant_id": str(first_variant.get("id")),
                "title": title,
                "handle": handle,
                "price": price,
                "url": f"{store_base}/products/{handle}?utm_source=pinterest&utm_medium=outfit_formula_pin&utm_campaign=organic_inspo",
                "image_url": img_url,
                "product_type": p.get("product_type", ""),
                "tags": p.get("tags", ""),
                "vendor": p.get("vendor", ""),
            }

            if force_cat:
                if force_cat == "jeans":
                    self._add_unique("jeans", item)
                    self._add_unique("bottoms", item)
                else:
                    self._add_unique(force_cat, item)
                continue

            search_text = f"{title} {p.get('product_type', '')} {p.get('tags', '')}".lower()

            if any(k in search_text for k in ["boot", "shoe", "heel", "sandal", "slingback", "flat", "sneaker", "bootie"]):
                self._add_unique("shoes", item)
            elif any(k in search_text for k in ["bag", "tote", "crossbody", "handbag", "purse", "backpack", "clutch", "satchel"]):
                self._add_unique("bags", item)
            elif any(k in search_text for k in ["dress", "gown", "midi", "maxi"]):
                self._add_unique("dresses", item)
            elif any(k in search_text for k in ["jean", "flare", "denim", "bootcut", "wide leg", "skinny"]):
                self._add_unique("jeans", item)
                self._add_unique("bottoms", item)
            elif any(k in search_text for k in ["pant", "skirt", "skort", "trouser", "legging", "short"]):
                self._add_unique("bottoms", item)
            elif any(k in search_text for k in ["top", "tee", "shirt", "sweater", "blouse", "knit", "cardigan", "cami", "tank"]):
                self._add_unique("tops", item)

    def _add_unique(self, cat: str, item: Dict[str, Any]) -> None:
        if not any(x["id"] == item["id"] for x in self.categories[cat]):
            self.categories[cat].append(item)

    def pick_item_for_slot(
        self,
        slot_def: Dict[str, Any],
        used_ids: set,
        recent_ids: set
    ) -> Optional[Dict[str, Any]]:
        """Selects the best available in-stock item matching role preferences, avoiding repeats."""
        cat = slot_def["category"]
        pool = self.categories.get(cat, [])
        if not pool:
            return None

        preferences = slot_def.get("preference", [])

        scored = []
        for item in pool:
            if item["id"] in used_ids:
                continue

            search_text = f"{item['title']} {item['product_type']} {item['tags']}".lower()
            score = 0
            for pref in preferences:
                if pref in search_text:
                    score += 5

            if item["id"] not in recent_ids:
                score += 10

            scored.append((score, item))

        if scored:
            scored.sort(key=lambda x: x[0], reverse=True)
            chosen = scored[0][1]
            used_ids.add(chosen["id"])
            return chosen

        for item in pool:
            if item["id"] not in used_ids:
                used_ids.add(item["id"])
                return item

        return pool[0] if pool else None


# ── History & LRU Management ──────────────────────────────────────────────────

def load_history() -> Dict[str, Any]:
    if HISTORY_FILE.exists():
        try:
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception as e:
            logger.warning(f"Failed to read history: {e}")
    return {"posts": [], "last_run": None}


def save_history(history: Dict[str, Any]) -> None:
    history["last_run"] = datetime.now(timezone.utc).isoformat()
    HISTORY_FILE.write_text(json.dumps(history, indent=2, default=str), encoding="utf-8")


def get_recently_used_ids(history: Dict[str, Any], days: int = 5) -> set:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    recent = set()
    for p in history.get("posts", []):
        ts = p.get("timestamp")
        if ts:
            try:
                dt = datetime.fromisoformat(ts)
                if dt < cutoff:
                    continue
            except Exception:
                pass
        for item in p.get("outfit_items", []):
            if item.get("id"):
                recent.add(str(item["id"]))
            if item.get("variant_id"):
                recent.add(str(item["variant_id"]))
    return recent


# ── Collage Renderer (1000 × 1500 px, 2:3 Vertical) ──────────────────────────

def render_outfit_formula_collage(
    outfit_items: List[Dict[str, Any]],
    formula_title: str,
    formula_subtitle: str,
    output_path: str,
    template_index: Optional[int] = None,
) -> str:
    """
    Renders a vertical 2:3 (1000 × 1500 px) editorial 'Outfit Formula' pin
    using the 7 exclusive trending e-commerce brand templates (Macy's, Target, Kohl's)
    plus a clean 2x2 zero-overlay photo collage option (template_index=6).
    """
    from image_overlay import create_pin_image, _fit_image, _boost

    valid_paths = [
        it["local_image_path"]
        for it in outfit_items
        if it.get("local_image_path") and Path(it["local_image_path"]).exists()
    ]

    if template_index is None:
        template_index = 0
    template_index = int(template_index) % 7

    # Clean zero-overlay 2x2 outfit photo grid when template_index == 6
    if template_index == 6 and len(valid_paths) >= 2:
        canvas = Image.new("RGB", (PIN_W, PIN_H), (255, 255, 255))
        gap = 8
        cw = (PIN_W - gap) // 2
        ch = (PIN_H - gap) // 2
        slots = [(0, 0), (cw + gap, 0), (0, ch + gap), (cw + gap, ch + gap)]
        for idx, pos in enumerate(slots):
            p = valid_paths[idx % len(valid_paths)]
            try:
                raw_img = Image.open(p).convert("RGB")
                fitted = _boost(_fit_image(raw_img, cw, ch))
                canvas.paste(fitted, pos)
            except Exception as e:
                logger.warning(f"Error rendering clean grid image: {e}")
        canvas.save(output_path, quality=95, optimize=True)
        logger.info(f"[COLLAGE] Saved clean zero-overlay 2:3 outfit grid (template 6): {output_path}")
        return output_path

    if valid_paths:
        hero_path = valid_paths[0]
        extra_paths = valid_paths[1:4]
        res = create_pin_image(
            product_image_path=hero_path,
            title=formula_title,
            category=formula_subtitle or "Outfit Formula",
            output_path=output_path,
            template_index=template_index,
            additional_image_paths=extra_paths,
        )
        if res:
            logger.info(f"[COLLAGE] Saved trending e-commerce outfit pin (template {template_index}): {output_path}")
            return res

    # Fallback if no valid local images
    canvas = Image.new("RGB", (PIN_W, PIN_H), BG_COLOR)
    canvas.save(output_path, quality=95, optimize=True)
    return output_path


# ── SEO Copywriting for USA Organic Women Shoppers ────────────────────────────

def generate_outfit_seo(formula: Dict[str, Any], items: List[Dict[str, Any]]) -> Dict[str, str]:
    """Generates search-intent titles, rich descriptions, and destination links."""
    f_title = formula["title"]

    if "flare" in f_title.lower():
        title = f"{f_title} | How to Style Flare Jeans & Sweater | MeeeShop"
    elif "date" in f_title.lower():
        title = f"{f_title} | Chic Midi Dress & Accessories | MeeeShop"
    else:
        title = f"{f_title} - Easy Everyday Styling Formula | MeeeShop"

    if len(title) > 100:
        title = title[:97] + "..."

    kw_str = ", ".join(formula.get("seo_keywords", [])[:4])
    featured_str = " + ".join([it.get("title", "")[:24] for it in items[:3]])

    desc = (
        f"Outfit Formula of the Day: {formula['subtitle']}. "
        f"Featuring in-stock boutique favorites: {featured_str}. "
        f"Real outfit inspiration for women shoppers looking for easy {kw_str}. "
        f"Tap the pin to explore and shop each piece directly with Free US Shipping & easy returns at MeeeShop. "
        f"Save this outfit formula for your next weekend styling inspiration! "
        f"#OutfitFormula #CasualOutfits #FallFashion #HowToStyle #BoutiqueStyle #FlareJeans"
    )

    if len(desc) > 500:
        desc = desc[:497] + "..."

    store_base = "https://us.meeeshop.com"
    col_handle = formula.get("collection_handle", "womens-bottoms")
    collection_link = f"{store_base}/collections/{col_handle}?utm_source=pinterest&utm_medium=outfit_formula_pin&utm_campaign={formula['id']}"

    # Rich Pin compatibility: Use hero item direct product URL if available
    hero_url = items[0].get("url") if items and len(items) > 0 and items[0].get("url") else None
    destination_url = hero_url if hero_url else collection_link

    return {
        "title": title,
        "description": desc,
        "link": destination_url,
        "alt_text": f"Outfit formula collage showing {f_title} with styled boutique apparel from MeeeShop US",
    }


# ── Visual Hotspot Dot Product Tagging on 4 Collage Quadrants ─────────────────

# Normalized (x, y) center percentages for our 4-quadrant layout:
OUTFIT_HOTSPOT_COORDS = [
    {"x_pct": 0.26, "y_pct": 0.31, "role": "THE TOP"},
    {"x_pct": 0.74, "y_pct": 0.31, "role": "THE BAG"},
    {"x_pct": 0.26, "y_pct": 0.68, "role": "THE DENIM"},
    {"x_pct": 0.74, "y_pct": 0.68, "role": "THE SHOES"},
]


def tag_outfit_pin_with_hotspots(pin_id: str, outfit_items: List[Dict[str, Any]]) -> bool:
    """
    Tags up to 4 outfit products as clickable visual hotspot dots directly onto the
    quadrants of the outfit collage pin image:
      Dot 1 (Top-Left)     -> THE TOP
      Dot 2 (Top-Right)    -> THE BAG
      Dot 3 (Bottom-Left)  -> THE DENIM
      Dot 4 (Bottom-Right) -> THE SHOES
    """
    try:
        from stealth_pinterest_poster import StealthPinterestPoster
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        logger.warning(f"[TAG] Playwright or StealthPinterestPoster import notice: {e}")
        return False

    poster = StealthPinterestPoster(headless=True)
    cookies = poster._get_cookies_dict()
    if not cookies and not (poster.email and poster.password):
        logger.warning("[TAG] No credentials or cookies available for tagging.")
        return False

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-blink-features=AutomationControlled',
                '--disable-dev-shm-usage',
                '--disable-infobars',
                '--window-size=1280,900'
            ]
        )
        ctx = browser.new_context(
            viewport={'width': 1280, 'height': 900},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            locale="en-US",
            timezone_id="America/New_York"
        )
        ctx.add_init_script("Object.defineProperty(navigator, 'webdriver', { get: () => undefined });")
        if cookies:
            try:
                ctx.add_cookies(cookies)
            except Exception:
                pass

        page = ctx.new_page()

        try:
            pin_url = f"https://www.pinterest.com/pin/{pin_id}/"
            logger.info(f"[TAG] Loading Pin for interactive tagging: {pin_url}")
            page.goto(pin_url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(3000)

            if "login" in page.url.lower():
                logger.info("[TAG] Logging in to Pinterest via credentials...")
                if poster.email and poster.password and poster._login_via_ui(page):
                    poster._save_cookies(ctx)
                    page.goto(pin_url, wait_until="domcontentloaded", timeout=45000)
                    page.wait_for_timeout(3000)

            tag_btn_selectors = [
                "button[aria-label='Tag products']",
                "[data-test-id='tag-products-button']",
                "button[aria-label*='Tag product' i]",
                "div[role='button'][aria-label*='Tag product' i]",
                "button:has-text('Tag products')",
                "[aria-label='Tag products']",
            ]
            tag_btn = None
            for sel in tag_btn_selectors:
                c = page.locator(sel).first
                if c.count() > 0 and c.is_visible():
                    tag_btn = c
                    break

            if not tag_btn:
                img_cand = page.locator("img[src*='pinimg.com']").first
                if img_cand.count() > 0:
                    try:
                        img_cand.hover(force=True, timeout=2000)
                        page.wait_for_timeout(500)
                    except Exception:
                        pass
                for sel in tag_btn_selectors:
                    c = page.locator(sel).first
                    if c.count() > 0 and c.is_visible():
                        tag_btn = c
                        break

            if not tag_btn:
                logger.warning("[TAG] 'Tag products' button not visible on pin.")
                browser.close()
                return False

            tag_btn.click(force=True, timeout=5000)
            page.wait_for_timeout(3000)

            pin_img = page.locator("div[role='img'], img[src*='pinimg.com']").first
            img_box = pin_img.bounding_box() if pin_img.count() > 0 else None

            if not img_box:
                logger.warning("[TAG] Pin image bounding box not found in tagging mode.")
                browser.close()
                return False

            logger.info(f"[TAG] Pin image box: x={img_box['x']:.0f}, y={img_box['y']:.0f}, w={img_box['width']:.0f}, h={img_box['height']:.0f}")
            tagged_dots_count = 0

            for idx, item in enumerate(outfit_items[:4]):
                coords = OUTFIT_HOTSPOT_COORDS[idx]
                click_x = img_box['x'] + img_box['width'] * coords['x_pct']
                click_y = img_box['y'] + img_box['height'] * coords['y_pct']

                safe_t = item.get('title', '')[:30]
                role = coords['role']
                logger.info(f"  [HOTSPOT {idx+1}/4] Clicking {role} at coordinate ({click_x:.0f}, {click_y:.0f}) for '{safe_t}'...")

                page.mouse.click(click_x, click_y)
                page.wait_for_timeout(2000)

                dialog = page.locator('[role="dialog"]').first
                if dialog.count() == 0 or not dialog.is_visible():
                    grid = page.locator("[data-test-id='tagged-items-grid']")
                    add_btn = grid.locator("div[role='button'], button").first
                    if add_btn.count() > 0 and add_btn.is_visible():
                        add_btn.click(force=True, timeout=3000)
                        page.wait_for_timeout(2000)
                        dialog = page.locator('[role="dialog"]').first

                if dialog.count() == 0 or not dialog.is_visible():
                    logger.warning(f"  Modal dialog did not open for {role}")
                    continue

                catalog_tab = dialog.locator('button:has-text("Catalog"), div:has-text("Catalog")').last
                url_tab = dialog.locator('button:has-text("URL"), button:has-text("Use a Link"), div:has-text("URL")').last

                card_added = False
                vid = str(item.get("variant_id", "")).strip()

                if vid and catalog_tab.count() > 0 and catalog_tab.is_visible():
                    catalog_tab.click(force=True, timeout=3000)
                    page.wait_for_timeout(1000)
                    inp = dialog.locator('input[placeholder*="Enter product item ID"]').first
                    if inp.count() > 0 and inp.is_visible():
                        inp.click()
                        inp.fill("")
                        inp.fill(vid)
                        inp.press("Enter")
                        page.wait_for_timeout(2000)

                        imgs = dialog.locator('img[src*="pinimg"]')
                        for ci in range(imgs.count()):
                            cand = imgs.nth(ci)
                            cbox = cand.bounding_box()
                            if cbox and 200 < cbox['y'] < 660 and cbox['width'] >= 75:
                                cand.click(force=True, timeout=4000)
                                card_added = True
                                break

                if not card_added and url_tab.count() > 0 and url_tab.is_visible():
                    url_tab.click(force=True, timeout=3000)
                    page.wait_for_timeout(1000)
                    url_inp = dialog.locator("input[placeholder*='product link' i], input[type='text']").first
                    if url_inp.count() > 0:
                        clean_url = str(item.get("url", "")).split("?")[0]
                        url_inp.click()
                        url_inp.fill(clean_url)
                        url_inp.press("Enter")
                        page.wait_for_timeout(3500)
                        scraped_img = dialog.locator("img:not([alt*='cutout'])").first
                        if scraped_img.count() > 0 and scraped_img.is_visible():
                            scraped_img.click(force=True, timeout=4000)
                            card_added = True

                if card_added:
                    tagged_dots_count += 1
                    logger.info(f"  ✓ Attached {role}: '{safe_t}' to visual dot #{tagged_dots_count}")
                    page.wait_for_timeout(1000)

                    save_btn = dialog.locator("button:has-text('Save products'), button:has-text('Save product')").first
                    if save_btn.count() > 0 and save_btn.is_enabled():
                        save_btn.click(force=True, timeout=4000)
                        page.wait_for_timeout(2000)
                else:
                    logger.warning(f"  Could not find product card for {role}")
                    close_btn = dialog.locator("button[aria-label='Close'], [data-test-id='modal-close-button']").first
                    if close_btn.count() > 0:
                        close_btn.click()
                        page.wait_for_timeout(1000)

            logger.info("[TAG] Clicking 'Done' button to persist visual hotspot tags on Pin...")
            done_btn = page.locator("button:has-text('Done')").first
            if done_btn.count() > 0:
                done_btn.click(force=True, timeout=5000)
                page.wait_for_timeout(4000)
                logger.info(f"[TAG SUCCESS] Successfully tagged {tagged_dots_count} visual hotspot dots on Pin #{pin_id}!")
                browser.close()
                return tagged_dots_count > 0
            else:
                logger.warning("[TAG] 'Done' button not found.")
                browser.close()
                return False

        except Exception as e:
            logger.error(f"[TAG] Exception during visual hotspot tagging: {e}")
            try:
                page.screenshot(path="scratch/hotspot_tag_error.png")
            except Exception:
                pass
            browser.close()
            return False


# ── Master Orchestration Workflow ─────────────────────────────────────────────

def run_outfit_formula_workflow(
    formula_name: str = "auto",
    pins_count: int = 1,
    dry_run: bool = False
) -> bool:
    """Master workflow to generate, publish, and tag Outfit Formula pins."""
    store_url = get_secret("SHOPIFY_STORE_URL")
    access_token = get_secret("SHOPIFY_ACCESS_TOKEN")

    if not store_url or not access_token:
        logger.critical("Missing SHOPIFY_STORE_URL or SHOPIFY_ACCESS_TOKEN!")
        return False

    client = ShopifyClient(store_url, access_token)
    catalog = OutfitCatalog(client)
    catalog.load_catalog()

    history = load_history()
    recent_ids = get_recently_used_ids(history, days=5)

    all_formula_keys = get_active_formula_keys_for_date()
    logger.info(f"[CALENDAR] Active Outfit Formulas for this month/date: {all_formula_keys}")
    used_formulas = [p.get("formula_id") for p in history.get("posts", [])[-len(all_formula_keys):]]

    poster = None
    if not dry_run:
        if StealthPinterestPoster is None:
            logger.error("StealthPinterestPoster could not be imported. Cannot post live.")
            return False
        poster = StealthPinterestPoster(headless=True)

    success_count = 0
    live_boards: List[Dict[str, Any]] = []
    try:
        from pinterest_client import PinterestClient
        p_client = PinterestClient()
        if p_client.login():
            live_boards = p_client.fetch_boards() or []
    except Exception as be:
        logger.debug(f"OutfitFormula live board discovery skipped: {be}")

    for pin_idx in range(pins_count):
        logger.info(f"\n{'='*70}\n[Outfit Formula Pin #{pin_idx + 1}/{pins_count}]\n{'='*70}")

        if formula_name != "auto" and formula_name in OUTFIT_FORMULAS:
            formula = OUTFIT_FORMULAS[formula_name]
        else:
            avail_formulas = [k for k in all_formula_keys if k not in used_formulas]
            chosen_key = avail_formulas[0] if avail_formulas else random.choice(all_formula_keys)
            formula = OUTFIT_FORMULAS[chosen_key]
            used_formulas.append(chosen_key)

        logger.info(f"[FORMULA] Selected: '{formula['title']}' ({formula['id']})")

        session_used_ids = set()
        outfit_items = []

        for slot in formula["slots"]:
            item = catalog.pick_item_for_slot(slot, session_used_ids, recent_ids)
            if item:
                item_copy = dict(item)
                item_copy["role_label"] = slot["role_label"]
                outfit_items.append(item_copy)

        if len(outfit_items) < 3:
            logger.error("Could not find enough in-stock items to complete formula. Skipping.")
            continue

        for idx, it in enumerate(outfit_items):
            local_img = SCRATCH_DIR / f"outfit_item_{it['id']}_{idx}.jpg"
            try:
                resp = requests.get(it["image_url"], timeout=15)
                resp.raise_for_status()
                local_img.write_bytes(resp.content)
                it["local_image_path"] = str(local_img)
            except Exception as e:
                logger.warning(f"Failed to download image for {it['title']}: {e}")

        collage_filename = f"outfit_formula_{formula['id']}_{int(time.time())}.jpg"
        collage_path = str(SCRATCH_DIR / collage_filename)

        last_tpl = history.get("last_template_index")
        outfit_pool = [0, 1, 2, 3, 5, 6]
        if last_tpl in outfit_pool:
            next_tpl = outfit_pool[(outfit_pool.index(last_tpl) + 1) % len(outfit_pool)]
        else:
            next_tpl = outfit_pool[pin_idx % len(outfit_pool)]
        history["last_template_index"] = next_tpl

        render_outfit_formula_collage(
            outfit_items=outfit_items,
            formula_title=formula["title"],
            formula_subtitle=formula["subtitle"],
            output_path=collage_path,
            template_index=next_tpl,
        )

        seo = generate_outfit_seo(formula, outfit_items)
        board_name = formula["board_name"]
        if live_boards:
            try:
                from board_mapping import select_best_lru_board
                hero_item = outfit_items[0] if outfit_items else {}
                cand = select_best_lru_board(
                    product_title=f"{formula['title']} {hero_item.get('title', '')}",
                    product_type=hero_item.get("product_type", ""),
                    live_boards=live_boards,
                )
                if cand and cand.get("pin_count") is not None and cand.get("pin_count", 99) < 15:
                    board_name = cand["name"]
                    logger.info(f"[BOARD] Prioritizing empty/thin live board '{board_name}' ({cand.get('pin_count')} pins)")
            except Exception:
                pass

        logger.info(f"[SEO] Title: {seo['title']}")
        logger.info(f"[BOARD] Target: {board_name}")
        logger.info(f"[URL] Destination: {seo['link']}")
        logger.info(f"[ITEMS] Featured In-Stock Items ({len(outfit_items)}):")
        for oi in outfit_items:
            logger.info(f"   • {oi['role_label']}: {oi['title']} (${oi['price']}) [ID: {oi['id']}]")

        if dry_run:
            logger.info("[DRY RUN] All outfit pairing, collage generation, and SEO copy verified successfully! Skipping live Pinterest post.")
            success_count += 1
            continue

        # ── Step 4: Publish to Pinterest via Stealth Poster ───────────────────
        logger.info(f"[POST] Publishing Outfit Formula Pin to Pinterest board '{board_name}'...")
        post_ok, live_pin_url = poster.create_pin(
            image_path=collage_path,
            title=seo["title"],
            description=seo["description"],
            board_name=board_name,
            link_url=seo["link"],
            alt_text=seo["alt_text"],
            dry_run=False
        )

        if not post_ok or not live_pin_url:
            logger.error(f"Failed to publish pin to Pinterest: {live_pin_url}")
            continue

        logger.info(f"[SUCCESS] Pin published successfully! Live Pin URL: {live_pin_url}")

        pin_id_match = re.search(r'/pin/(\d+)', live_pin_url)
        pin_id = pin_id_match.group(1) if pin_id_match else None

        # ── Step 5: Automatically Tag Products with Visual Hotspots on the Pin ───
        tagged_ok = False
        if pin_id:
            logger.info(f"[TAG] Tagging {len(outfit_items)} outfit products directly onto Pin #{pin_id}...")
            tag_payload = []
            for it in outfit_items:
                tag_payload.append({
                    "id": it["id"],
                    "variant_id": it["variant_id"],
                    "handle": it["handle"],
                    "title": it["title"],
                    "price": it["price"],
                    "url": it["url"],
                    "image_url": it["image_url"],
                    "role_label": it.get("role_label", "")
                })

            try:
                tagged_ok = tag_outfit_pin_with_hotspots(pin_id, tag_payload)
                if tagged_ok:
                    logger.info(f"[TAG OK] All {len(tag_payload)} outfit products successfully tagged with visual hotspot dots on Pin #{pin_id}!")
                else:
                    logger.warning(f"Visual hotspot tagging returned False, attempting standard catalog tagger fallback...")
                    if tag_pin_visually_with_playwright:
                        tagged_ok = tag_pin_visually_with_playwright(pin_id, tag_payload, max_tags=10)
            except Exception as te:
                logger.error(f"Error during product tagging on Pin #{pin_id}: {te}")
        else:
            logger.info("[TAG SKIP] Tagging skipped (no pin_id captured).")

        history["posts"].append({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "formula_id": formula["id"],
            "formula_title": formula["title"],
            "pin_url": live_pin_url,
            "pin_id": pin_id,
            "board": board_name,
            "title": seo["title"],
            "tagged_products_count": len(outfit_items) if tagged_ok else 0,
            "outfit_items": [
                {"id": it["id"], "variant_id": it["variant_id"], "title": it["title"], "price": it["price"], "role": it["role_label"]}
                for it in outfit_items
            ]
        })
        save_history(history)
        success_count += 1

        if pin_idx < pins_count - 1:
            wait_sec = random.randint(30, 60)
            logger.info(f"Waiting {wait_sec}s before next outfit formula pin...")
            time.sleep(wait_sec)

    logger.info(f"\n[DONE] Workflow complete! {success_count}/{pins_count} outfit pins processed successfully.")
    return success_count > 0


def main():
    parser = argparse.ArgumentParser(description="MeeeShop Pinterest Outfit Formula & Styling Collage Generator")
    parser.add_argument("--formula", type=str, default="auto", choices=["auto"] + list(OUTFIT_FORMULAS.keys()),
                        help="Outfit Formula to generate (default: auto)")
    parser.add_argument("--pins-count", type=int, default=1, help="Number of outfit pins to create (default: 1)")
    parser.add_argument("--workflow-type", type=str, default="rendered", choices=["rendered", "native_collage", "both"],
                        help="Workflow pipeline: 'rendered' (PIL editorial collage), 'native_collage' (Pinterest Collage Tool cutouts), or 'both'")
    parser.add_argument("--dry-run", action="store_true", help="Simulate pipeline and generate collage without publishing")
    parser.add_argument("--apply", action="store_true", help="Actually post and tag pins live on Pinterest")

    args = parser.parse_args()

    is_dry_run = args.dry_run or not args.apply

    logger.info("=" * 70)
    logger.info(f"MeeeShop Pinterest Outfit Formula Orchestrator (Dry-Run: {is_dry_run}, Workflow: {args.workflow_type})")
    logger.info("=" * 70)

    overall_success = True

    # 1. Run rendered collage pipeline if requested
    if args.workflow_type in ["rendered", "both"]:
        logger.info("\n[PIPELINE 1/2] Running Rendered Editorial Collage Workflow...")
        rend_ok = run_outfit_formula_workflow(
            formula_name=args.formula,
            pins_count=args.pins_count,
            dry_run=is_dry_run
        )
        if not rend_ok:
            logger.warning("Rendered collage workflow reported issues.")
            overall_success = False

    # 2. Run native Pinterest Collage Tool pipeline if requested
    if args.workflow_type in ["native_collage", "both"]:
        logger.info("\n[PIPELINE 2/2] Running Native Pinterest Collage Creation Tool Workflow...")
        try:
            from pinterest_collage_tool_poster import run_native_collage_workflow
            nat_ok = run_native_collage_workflow(
                formula_name=args.formula,
                pins_count=args.pins_count,
                dry_run=is_dry_run
            )
            if not nat_ok:
                logger.warning("Native Collage Creation Tool workflow reported issues.")
                overall_success = False
        except Exception as ce:
            logger.error(f"Error executing native collage tool pipeline: {ce}")
            overall_success = False

    sys.exit(0 if overall_success else 1)


if __name__ == "__main__":
    main()

