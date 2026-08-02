import re
import time
import requests
from config import ERROR_LOG

SERPAPI_BASE = "https://serpapi.com/search.json"

# A SerpApi recebe a chave como parâmetro de URL, e exceções da requests
# costumam trazer a URL inteira na mensagem. Sem isso, um erro de rede
# gravaria a chave em texto puro no log.
_KEY_IN_TEXT = re.compile(r"(api_key=)[^&\s'\"]+", re.IGNORECASE)


def _redact(msg: str) -> str:
    return _KEY_IN_TEXT.sub(r"\1***", str(msg))


def _log_error(msg: str):
    import datetime
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(ERROR_LOG, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] {_redact(msg)}\n")


def _extract_results(data: dict) -> list[dict]:
    """SerpApi retorna local_results (lista) para buscas amplas, mas
    place_results (objeto único) quando a query casa exatamente com um negócio."""
    raw = data.get("local_results")
    if not raw and data.get("place_results"):
        raw = [data["place_results"]]
    return raw or []


def _radius_to_zoom(radius: int) -> int:
    if radius <= 500:
        return 16
    elif radius <= 1500:
        return 15
    elif radius <= 3000:
        return 14
    return 13


def _normalize(item: dict) -> dict:
    """Converte resultado do SerpApi para o formato interno usado pelo analyzer."""
    photos = [{"name": item["thumbnail"]}] if item.get("thumbnail") else []

    hours_raw = item.get("operating_hours") or item.get("hours")
    regular_opening_hours = {"weekdayDescriptions": [str(hours_raw)]} if hours_raw else None

    desc = item.get("description") or item.get("editorial_summary")
    editorial_summary = {"text": desc} if desc else None

    types = item.get("types") or []
    if not types and item.get("type"):
        types = [item["type"].lower().replace(" ", "_")]

    return {
        "id": item.get("place_id") or item.get("data_id", ""),
        "displayName": {"text": item.get("title", "Desconhecido")},
        "rating": item.get("rating"),
        "userRatingCount": item.get("reviews") or 0,
        "formattedAddress": item.get("address", ""),
        "location": item.get("gps_coordinates", {}),
        "businessStatus": "OPERATIONAL",
        "types": types,
        "websiteUri": item.get("website"),
        "regularOpeningHours": regular_opening_hours,
        "photos": photos or None,
        "editorialSummary": editorial_summary,
    }


def search_places(query: str, latitude: float, longitude: float, radius: int, api_key: str, max_results: int = 20) -> list[dict]:
    zoom = _radius_to_zoom(radius)
    params = {
        "engine": "google_maps",
        "q": query,
        "ll": f"@{latitude},{longitude},{zoom}z",
        "type": "search",
        "hl": "pt",
        "gl": "br",
        "api_key": api_key,
    }

    for attempt in range(2):
        try:
            resp = requests.get(SERPAPI_BASE, params=params, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            if "error" in data:
                raise ValueError(data["error"])
            raw = _extract_results(data)
            return [_normalize(r) for r in raw[:max_results]]
        except Exception as e:
            if attempt == 0:
                time.sleep(2)
            else:
                msg = f"search_places falhou para '{query}': {e}"
                print(f"  [AVISO] {_redact(msg)}")
                _log_error(msg)
                return []


def get_place_details(place_id: str, api_key: str) -> dict:
    params = {
        "engine": "google_maps",
        "place_id": place_id,
        "hl": "pt",
        "api_key": api_key,
    }

    for attempt in range(2):
        try:
            resp = requests.get(SERPAPI_BASE, params=params, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            if "error" in data:
                raise ValueError(data["error"])
            place = data.get("place_results", {})
            return _normalize(place) if place else {}
        except Exception as e:
            if attempt == 0:
                time.sleep(2)
            else:
                msg = f"get_place_details falhou para '{place_id}': {e}"
                print(f"  [AVISO] {_redact(msg)}")
                _log_error(msg)
                return {}


def get_place_profile(place_id: str, api_key: str) -> dict:
    """Busca o perfil completo de um negócio (place_results) e extrai sinais
    REAIS de completude — o que a busca por local_results não entrega."""
    params = {
        "engine": "google_maps",
        "place_id": place_id,
        "hl": "pt",
        "gl": "br",
        "api_key": api_key,
    }

    for attempt in range(2):
        try:
            resp = requests.get(SERPAPI_BASE, params=params, timeout=20)
            resp.raise_for_status()
            data = resp.json()
            if "error" in data:
                raise ValueError(data["error"])
            pr = data.get("place_results", {})
            if not pr:
                return {}
            return _parse_profile(pr)
        except Exception as e:
            if attempt == 0:
                time.sleep(2)
            else:
                msg = f"get_place_profile falhou para '{place_id}': {e}"
                print(f"  [AVISO] {_redact(msg)}")
                _log_error(msg)
                return {}


def _parse_profile(pr: dict) -> dict:
    types = pr.get("type") or pr.get("types") or []
    if isinstance(types, str):
        types = [types]
    primary_category = types[0] if types else None

    # extensions: lista de dicts {grupo: [valores]}
    extensions = pr.get("extensions") or []
    attribute_count = 0
    attribute_groups = []
    for grp in extensions:
        if isinstance(grp, dict):
            for k, v in grp.items():
                attribute_groups.append(k)
                if isinstance(v, list):
                    attribute_count += len(v)
                else:
                    attribute_count += 1

    hours = pr.get("hours") or []
    posts = pr.get("posts") or []
    images = pr.get("images") or []
    user_reviews = pr.get("user_reviews") or {}

    # contagem aproximada de fotos: SerpApi devolve uma amostra em images
    photo_count = len(images) if isinstance(images, list) else 0

    return {
        "place_id": pr.get("place_id", ""),
        "business_name": pr.get("title", ""),
        "primary_category": primary_category,
        "all_categories": types,
        "category_count": len(types),
        "rating": pr.get("rating"),
        "review_count": pr.get("reviews") or 0,
        "has_website": bool(pr.get("website")),
        "website": pr.get("website", ""),
        "has_phone": bool(pr.get("phone")),
        "has_hours": bool(hours),
        "hours_last_updated": pr.get("hours_last_updated", ""),
        "has_description": bool(pr.get("description")),
        "description": pr.get("description", ""),
        "has_posts": bool(posts),
        "post_count": len(posts) if isinstance(posts, list) else 0,
        "photo_count": photo_count,
        "has_photos": photo_count > 0,
        "attribute_count": attribute_count,
        "attribute_groups": attribute_groups,
        "open_state": pr.get("open_state", ""),
        "address": pr.get("address", ""),
    }


def find_place_id(business_name: str, city: str, api_key: str) -> list[dict]:
    params = {
        "engine": "google_maps",
        "q": f"{business_name} {city}",
        "type": "search",
        "hl": "pt",
        "gl": "br",
        "api_key": api_key,
    }

    try:
        resp = requests.get(SERPAPI_BASE, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        if "error" in data:
            raise ValueError(data["error"])
        raw = _extract_results(data)[:5]
        return [
            {
                "id": r.get("place_id") or r.get("data_id", ""),
                "displayName": {"text": r.get("title", "")},
                "formattedAddress": r.get("address", ""),
                "businessStatus": "OPERATIONAL",
                "gps_coordinates": r.get("gps_coordinates", {}),
            }
            for r in raw
        ]
    except Exception as e:
        print(f"  [ERRO] Busca de Place ID falhou: {_redact(e)}")
        return []
