"""Resolve URLs do Google Maps (longas ou curtas) para um negócio identificável."""
import re
import urllib.parse

import requests

SERPAPI_BASE = "https://serpapi.com/search.json"


def expand_short_url(url: str) -> str:
    host = urllib.parse.urlparse(url).netloc.lower()
    if "goo.gl" in host or "g.co" in host:
        try:
            resp = requests.get(url, allow_redirects=True, timeout=10)
            return resp.url
        except Exception:
            return url
    return url


def parse_maps_url(url: str) -> dict:
    """Extrai nome, lat/lng, data_id e CID de uma URL longa do Google Maps."""
    out = {"name": None, "lat": None, "lng": None, "data_id": None, "cid": None}

    m = re.search(r"/maps/place/([^/@?]+)", url)
    if m:
        out["name"] = urllib.parse.unquote_plus(m.group(1)).replace("+", " ").strip()

    m = re.search(r"@(-?\d+\.\d+),(-?\d+\.\d+)", url)
    if m:
        out["lat"] = float(m.group(1))
        out["lng"] = float(m.group(2))

    # !3d / !4d no blob data= são as coordenadas exatas do pin (preferíveis ao viewport)
    m = re.search(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", url)
    if m:
        out["lat"] = float(m.group(1))
        out["lng"] = float(m.group(2))

    m = re.search(r"!1s(0x[0-9a-fA-F]+:0x[0-9a-fA-F]+)", url)
    if m:
        out["data_id"] = m.group(1)
        try:
            out["cid"] = str(int(out["data_id"].split(":")[1], 16))
        except (IndexError, ValueError):
            pass

    # URLs do tipo ?cid=123456
    m = re.search(r"[?&]cid=(\d+)", url)
    if m:
        out["cid"] = m.group(1)

    return out


def resolve_url_to_place(url: str, api_key: str) -> dict:
    """Retorna {ok, candidate?, parsed?, error?}. candidate no formato de find_place_id."""
    expanded = expand_short_url(url.strip())
    parsed = parse_maps_url(expanded)

    if not parsed["name"] and not parsed["cid"]:
        return {"ok": False, "error": "URL não reconhecida — cole o link completo de um negócio no Google Maps."}

    params = {
        "engine": "google_maps",
        "type": "search",
        "hl": "pt",
        "gl": "br",
        "api_key": api_key,
        "q": parsed["name"] or "negócio",
    }
    if parsed["lat"] is not None:
        params["ll"] = f"@{parsed['lat']},{parsed['lng']},16z"
    if parsed["cid"]:
        params["ludocid"] = parsed["cid"]

    try:
        resp = requests.get(SERPAPI_BASE, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        if "error" in data:
            raise ValueError(data["error"])

        raw = data.get("local_results")
        if not raw and data.get("place_results"):
            raw = [data["place_results"]]
        raw = raw or []

        if not raw:
            # fallback: dados extraídos da própria URL ainda permitem cadastro
            if parsed["name"] and parsed["lat"] is not None:
                return {
                    "ok": True,
                    "candidate": {
                        "id": parsed["data_id"] or f"cid:{parsed['cid']}",
                        "displayName": {"text": parsed["name"]},
                        "formattedAddress": "(endereço não resolvido — dados da URL)",
                        "gps_coordinates": {"latitude": parsed["lat"], "longitude": parsed["lng"]},
                    },
                    "parsed": parsed,
                    "fallback": True,
                }
            return {"ok": False, "error": "Negócio não encontrado a partir da URL."}

        r = raw[0]
        gps = r.get("gps_coordinates") or {}
        if not gps and parsed["lat"] is not None:
            gps = {"latitude": parsed["lat"], "longitude": parsed["lng"]}

        return {
            "ok": True,
            "candidate": {
                "id": r.get("place_id") or r.get("data_id") or parsed["data_id"] or "",
                "displayName": {"text": r.get("title", parsed["name"] or "")},
                "formattedAddress": r.get("address", ""),
                "gps_coordinates": gps,
            },
            "parsed": parsed,
        }
    except Exception as e:
        return {"ok": False, "error": f"Falha ao resolver URL: {e}"}
