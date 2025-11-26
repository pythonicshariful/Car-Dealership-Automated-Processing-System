from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import google.generativeai as genai
import requests

import config

MODEL_NAME = "gemini-2.5-flash"
DEFAULT_CAPTION = "🚗 Entdecke jetzt unser neuestes Fahrzeughighlight! #Autohaus #PremiumCars #SofortVerfügbar"

genai.configure(api_key=config.GEMINI_API_KEY)


def _serialize_record(record: Dict[str, str] | None) -> str:
    if not record:
        return "Keine strukturierten Fahrzeugdaten verfügbar."
    return json.dumps(record, ensure_ascii=False, indent=2)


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


def generate_social_caption(record: Dict[str, str] | None) -> str:
    if not record:
        return DEFAULT_CAPTION

    prompt = (
        "Du bist ein Social-Media-Texter für ein deutsches Autohaus. "
        "Formuliere eine kurze, emotionale Facebook-Bildunterschrift (max. 420 Zeichen) "
        "basierend auf den Fahrzeugdaten. Der Text soll 1–2 Sätze enthalten und mit "
        "3 passenden Hashtags enden. Antworte ausschließlich als JSON im Format:\n"
        '{\n  "caption": "Text ohne Hashtags am Ende",\n  "hashtags": ["#Tag1", "#Tag2", "#Tag3"]\n}\n\n'
        f"Fahrzeugdaten:\n{_serialize_record(record)}"
    )

    try:
        model = genai.GenerativeModel(MODEL_NAME)
        response = model.generate_content(prompt)
        json_block = _extract_json_block(response.text or "")
        if not json_block:
            raise ValueError("Kein JSON im KI-Antworttext gefunden.")
        payload = json.loads(json_block)
        caption = str(payload.get("caption", "")).strip()
        hashtags: List[str] = [tag.strip() for tag in payload.get("hashtags", []) if tag.strip()]
        if hashtags:
            caption = f"{caption}\n\n{' '.join(hashtags)}"
        return caption or DEFAULT_CAPTION
    except Exception as exc:
        print(f"Caption generation failed: {exc}")
        return DEFAULT_CAPTION


def upload_to_facebook(
    image_path: Path, record: Dict[str, str] | None = None
) -> Dict[str, Any]:
    page_id = config.page_id
    access_token = config.access_token
    caption = generate_social_caption(record)

    url = f"https://graph.facebook.com/v19.0/{page_id}/photos"
    data = {"message": caption,"published": "true"}

    with open(image_path, "rb") as image_file:
        response = requests.post(
            url,
            data=data,
            
            files={"source": image_file},
            params={"access_token": access_token},
            timeout=60,
        )

    try:
        payload = response.json()
    except ValueError:
        payload = {"raw": response.text}

    if response.status_code >= 400:
        error_message = payload.get("error", payload)
        raise RuntimeError(f"Facebook Upload fehlgeschlagen: {error_message}")

    return {"caption": caption, "response": payload}


def _get_public_image_url_from_facebook(image_path: Path) -> str:
    """
    Uploads image to Facebook (unpublished) to get a public URL that Instagram can access.
    Returns the public image URL.
    """
    page_id = config.page_id
    access_token = config.access_token
    
    # Upload to Facebook as unpublished
    url = f"https://graph.facebook.com/v19.0/{page_id}/photos"
    data = {"published": "false"}  # Don't publish, just upload to get public URL
    
    with open(image_path, "rb") as image_file:
        response = requests.post(
            url,
            data=data,
            files={"source": image_file},
            params={"access_token": access_token},
            timeout=60,
        )
    
    try:
        payload = response.json()
    except ValueError:
        payload = {"raw": response.text}
    
    if response.status_code >= 400:
        error_message = payload.get("error", payload)
        raise RuntimeError(f"Facebook Upload für Instagram fehlgeschlagen: {error_message}")
    
    photo_id = payload.get("id") or payload.get("post_id")
    if not photo_id:
        raise RuntimeError(f"Keine Photo-ID von Facebook erhalten: {payload}")
    
    # Get the photo details to extract the public image URL
    photo_url = f"https://graph.facebook.com/v19.0/{photo_id}"
    photo_response = requests.get(
        photo_url,
        params={"access_token": access_token, "fields": "images"},
        timeout=60,
    )
    
    try:
        photo_data = photo_response.json()
    except ValueError:
        photo_data = {"raw": photo_response.text}
    
    if photo_response.status_code >= 400:
        # Fallback: construct URL from photo_id
        return f"https://graph.facebook.com/v19.0/{photo_id}/picture?access_token={access_token}"
    
    # Get the largest image URL
    images = photo_data.get("images", [])
    if images:
        # Images are sorted by size, first is usually largest
        return images[0].get("source", "")
    
    # Fallback
    return f"https://graph.facebook.com/v19.0/{photo_id}/picture?access_token={access_token}"


def upload_to_instagram(
    image_url: str | Path, record: Dict[str, str] | None = None
) -> Dict[str, Any]:
    """
    Uploads an image to Instagram (Instagram Graph API).

    Args:
        image_url: Either a publicly reachable URL (str) or a local file path (Path).
                   If it's a local path or localhost URL, it will be uploaded to Facebook
                   first to get a public URL.
        record: Optional vehicle record for caption generation.

    Important:
    - If `image_url` is a localhost URL or local file, it will be uploaded to Facebook
      (unpublished) first to get a public URL that Instagram can access.
    - Your Instagram business account must be connected to the Facebook Page and
      the access token must have `instagram_content_publish` permission.
    """

    # Use direct attribute access (like test.py) instead of getattr
    try:
        ig_user_id = config.instagram_business_id
        access_token = config.instagram_access_token
    except AttributeError as e:
        raise RuntimeError(
            f"Instagram-Konfiguration fehlt in config.py: {e}. "
            "Bitte `instagram_business_id` und `instagram_access_token` setzen."
        )

    # Check if image_url is a local file path or localhost URL
    if isinstance(image_url, Path):
        image_path = image_url
        print("[Instagram DEBUG] Local file path detected, uploading to Facebook first...")
        public_image_url = _get_public_image_url_from_facebook(image_path)
    elif isinstance(image_url, str):
        if image_url.startswith(("http://127.0.0.1", "http://localhost", "http://0.0.0.0")):
            raise RuntimeError(
                f"Instagram kann keine localhost-URLs verwenden: {image_url}\n"
                "Bitte die App auf einem öffentlich erreichbaren Server deployen, "
                "oder verwende die 'both' Option (Facebook + Instagram zusammen), "
                "die automatisch eine öffentliche URL erstellt."
            )
        public_image_url = image_url
    else:
        raise TypeError(f"Ungültiger image_url Typ: {type(image_url)}")

    # Debug: show which config module and values are actually loaded at runtime
    print("[Instagram DEBUG] config module file:", getattr(config, "__file__", "?"))
    print(
        "[Instagram DEBUG] Using instagram_business_id=",
        repr(ig_user_id),
        " image_url=",
        public_image_url,
    )

    if not ig_user_id or ig_user_id == "YOUR_INSTAGRAM_BUSINESS_ID":
        raise RuntimeError(
            f"Ungültige Instagram Business ID: {repr(ig_user_id)}. "
            "Bitte in config.py auf den echten Wert setzen (z.B. '17841474192070469')."
        )
    
    if not access_token or access_token == "YOUR_INSTAGRAM_ACCESS_TOKEN":
        raise RuntimeError(
            f"Ungültiger Instagram Access Token. "
            "Bitte in config.py auf den echten Wert setzen."
        )

    caption = generate_social_caption(record)

    # 1. Media-Container erstellen
    create_url = f"https://graph.facebook.com/v19.0/{ig_user_id}/media"
    print("[Instagram DEBUG] Create media URL:", create_url)
    create_data = {
        "image_url": public_image_url,
        "caption": caption,
    }

    create_response = requests.post(
        create_url,
        data=create_data,
        params={"access_token": access_token},
        timeout=60,
    )

    try:
        create_payload = create_response.json()
    except ValueError:
        create_payload = {"raw": create_response.text}

    if create_response.status_code >= 400:
        print(
            "[Instagram DEBUG] Media creation failed with status",
            create_response.status_code,
            "payload=",
            create_payload,
        )
        error_message = create_payload.get("error", create_payload)
        raise RuntimeError(
            f"Instagram Media-Erstellung fehlgeschlagen: {error_message}"
        )

    creation_id = create_payload.get("id")
    if not creation_id:
        raise RuntimeError(
            f"Instagram Media-Erstellung ohne creation_id: {create_payload}"
        )

    # 2. Media veröffentlichen
    publish_url = f"https://graph.facebook.com/v19.0/{ig_user_id}/media_publish"
    print("[Instagram DEBUG] Publish media URL:", publish_url)
    publish_data = {
        "creation_id": creation_id,
    }

    publish_response = requests.post(
        publish_url,
        data=publish_data,
        params={"access_token": access_token},
        timeout=60,
    )

    try:
        publish_payload = publish_response.json()
    except ValueError:
        publish_payload = {"raw": publish_response.text}

    if publish_response.status_code >= 400:
        print(
            "[Instagram DEBUG] Publish failed with status",
            publish_response.status_code,
            "payload=",
            publish_payload,
        )
        error_message = publish_payload.get("error", publish_payload)
        raise RuntimeError(f"Instagram Publish fehlgeschlagen: {error_message}")

    return {
        "caption": caption,
        "create_response": create_payload,
        "publish_response": publish_payload,
    }
