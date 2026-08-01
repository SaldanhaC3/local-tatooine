import json
import os
import pandas as pd
from datetime import date

import config

CSV_OPTS = dict(index=False, encoding="utf-8-sig", sep=";")

CLIENTS_COLS = [
    "client_id", "client_name", "place_id", "latitude", "longitude",
    "search_radius_meters", "keywords", "city", "created_at",
]

SNAPSHOT_COLS = [
    "search_date", "keyword", "position", "place_id", "business_name",
    "rating", "review_count", "has_website", "has_hours", "has_photos",
    "has_description", "categories", "address", "score", "is_client",
]

HISTORY_COLS = [
    "date", "keyword", "location", "position", "score", "total_results", "top1_score", "score_gap",
]

LOCATIONS_COLS = ["client_id", "label", "latitude", "longitude"]


def _clients_path() -> str:
    return os.path.join(config.CLIENTS_DIR, "clients.csv")


def load_clients() -> pd.DataFrame:
    path = _clients_path()
    if not os.path.exists(path):
        return pd.DataFrame(columns=CLIENTS_COLS)
    return pd.read_csv(path, encoding="utf-8-sig", sep=";", dtype=str)


def save_client(client_dict: dict):
    df = load_clients()
    cid = client_dict["client_id"]
    existing = df[df["client_id"] == cid]
    if existing.empty:
        new_row = pd.DataFrame([client_dict])
        df = pd.concat([df, new_row], ignore_index=True)
    else:
        for col, val in client_dict.items():
            df.loc[df["client_id"] == cid, col] = val
    df.to_csv(_clients_path(), **CSV_OPTS)


def _slug(text: str) -> str:
    import re
    import unicodedata
    nfkd = unicodedata.normalize("NFKD", text)
    ascii_str = nfkd.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", ascii_str.lower()).strip("_")


def save_snapshot(client_id: str, keyword: str, results: list[dict], client_place_id: str, location: str = "principal"):
    today = date.today().isoformat()
    kslug = _slug(keyword)
    lslug = _slug(location)
    path = os.path.join(config.SNAPSHOTS_DIR, f"{client_id}_{kslug}_loc-{lslug}_{today}.csv")

    rows = []
    for i, r in enumerate(results):
        rows.append({
            "search_date": today,
            "keyword": keyword,
            "position": i + 1,
            "place_id": r["place_id"],
            "business_name": r["business_name"],
            "rating": r.get("rating"),
            "review_count": r.get("review_count"),
            "has_website": r.get("has_website"),
            "has_hours": r.get("has_hours"),
            "has_photos": r.get("has_photos"),
            "has_description": r.get("has_description"),
            "categories": r.get("categories"),
            "address": r.get("address"),
            "score": r.get("score"),
            "is_client": r["place_id"] == client_place_id,
        })

    df = pd.DataFrame(rows, columns=SNAPSHOT_COLS)
    df.to_csv(path, **CSV_OPTS)
    return path


def append_history(client_id: str, keyword: str, position, score, total_results: int, top1_score, score_gap, location: str = "principal"):
    today = date.today().isoformat()
    path = os.path.join(config.HISTORY_DIR, f"{client_id}_ranking_history.csv")

    row = {
        "date": today,
        "keyword": keyword,
        "location": location,
        "position": position,
        "score": score,
        "total_results": total_results,
        "top1_score": top1_score,
        "score_gap": score_gap,
    }

    if os.path.exists(path):
        df = pd.read_csv(path, encoding="utf-8-sig", sep=";")
        df = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    else:
        df = pd.DataFrame([row], columns=HISTORY_COLS)

    df.to_csv(path, **CSV_OPTS)


def save_competitors(client_id: str, competitors: list[dict]):
    today = date.today().isoformat()
    path = os.path.join(config.COMPETITORS_DIR, f"{client_id}_competitors_{today}.csv")
    df = pd.DataFrame(competitors)
    df.to_csv(path, **CSV_OPTS)
    return path


def save_report(client_id: str, report_rows: list[dict]):
    today = date.today().isoformat()
    path = os.path.join(config.REPORTS_DIR, f"{client_id}_report_{today}.csv")
    df = pd.DataFrame(report_rows)
    df.to_csv(path, **CSV_OPTS)
    return path


def load_history(client_id: str) -> pd.DataFrame:
    path = os.path.join(config.HISTORY_DIR, f"{client_id}_ranking_history.csv")
    if not os.path.exists(path):
        return pd.DataFrame(columns=HISTORY_COLS)
    df = pd.read_csv(path, encoding="utf-8-sig", sep=";")
    if "location" not in df.columns:
        df["location"] = "principal"
    return df


def load_last_snapshot(client_id: str, keyword: str, location: str | None = None) -> pd.DataFrame:
    kslug = _slug(keyword)
    if location:
        prefix = f"{client_id}_{kslug}_loc-{_slug(location)}_"
    else:
        prefix = f"{client_id}_{kslug}_"
    files = sorted(
        [f for f in os.listdir(config.SNAPSHOTS_DIR) if f.startswith(prefix)],
        reverse=True,
    )
    if not files:
        return pd.DataFrame()
    path = os.path.join(config.SNAPSHOTS_DIR, files[0])
    return pd.read_csv(path, encoding="utf-8-sig", sep=";")


# ── localizações simuladas ───────────────────────────────────────────────────

def _locations_path() -> str:
    return os.path.join(config.CLIENTS_DIR, "locations.csv")


def load_locations(client_id: str, default_lat=None, default_lng=None) -> list[dict]:
    """Sempre inclui 'principal' (coordenadas do cliente) como primeira localização."""
    locs = []
    if default_lat is not None:
        locs.append({"label": "principal", "latitude": float(default_lat), "longitude": float(default_lng)})
    path = _locations_path()
    if os.path.exists(path):
        df = pd.read_csv(path, encoding="utf-8-sig", sep=";", dtype=str)
        for _, r in df[df["client_id"] == client_id].iterrows():
            locs.append({
                "label": r["label"],
                "latitude": float(r["latitude"]),
                "longitude": float(r["longitude"]),
            })
    return locs


def save_location(client_id: str, label: str, latitude, longitude):
    path = _locations_path()
    if os.path.exists(path):
        df = pd.read_csv(path, encoding="utf-8-sig", sep=";", dtype=str)
    else:
        df = pd.DataFrame(columns=LOCATIONS_COLS)
    mask = (df["client_id"] == client_id) & (df["label"] == label)
    df = df[~mask]
    df = pd.concat([df, pd.DataFrame([{
        "client_id": client_id, "label": label,
        "latitude": str(latitude), "longitude": str(longitude),
    }])], ignore_index=True)
    df.to_csv(path, **CSV_OPTS)


def delete_location(client_id: str, label: str):
    path = _locations_path()
    if not os.path.exists(path):
        return
    df = pd.read_csv(path, encoding="utf-8-sig", sep=";", dtype=str)
    df = df[~((df["client_id"] == client_id) & (df["label"] == label))]
    df.to_csv(path, **CSV_OPTS)


# ── log de buscas (controle de quota SerpApi) ────────────────────────────────

def append_search_log(n: int):
    path = os.path.join(config.DATA_DIR, "search_log.csv")
    today = date.today().isoformat()
    if os.path.exists(path):
        df = pd.read_csv(path, encoding="utf-8-sig", sep=";")
    else:
        df = pd.DataFrame(columns=["date", "count"])
    df = pd.concat([df, pd.DataFrame([{"date": today, "count": n}])], ignore_index=True)
    df.to_csv(path, **CSV_OPTS)


def searches_this_month() -> int:
    path = os.path.join(config.DATA_DIR, "search_log.csv")
    if not os.path.exists(path):
        return 0
    df = pd.read_csv(path, encoding="utf-8-sig", sep=";")
    month_prefix = date.today().isoformat()[:7]
    return int(df[df["date"].astype(str).str.startswith(month_prefix)]["count"].sum())


# ── perfil real do cliente (place_details) ───────────────────────────────────

def save_profile(client_id: str, profile: dict):
    profile = dict(profile)
    profile["captured_at"] = date.today().isoformat()
    path = os.path.join(config.PROFILE_DIR, f"{client_id}_profile.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)


def load_profile(client_id: str) -> dict:
    path = os.path.join(config.PROFILE_DIR, f"{client_id}_profile.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


# ── snapshots ao longo do tempo (velocidade de reviews) ──────────────────────

def load_snapshots_over_time(client_id: str, keyword: str) -> dict[str, pd.DataFrame]:
    """Retorna {data: DataFrame} de todos os snapshots de uma keyword (loc principal)."""
    kslug = _slug(keyword)
    prefix = f"{client_id}_{kslug}_loc-{_slug('principal')}_"
    out = {}
    if not os.path.exists(config.SNAPSHOTS_DIR):
        return out
    for fname in os.listdir(config.SNAPSHOTS_DIR):
        if fname.startswith(prefix) and fname.endswith(".csv"):
            d = fname.replace(prefix, "").replace(".csv", "")
            try:
                out[d] = pd.read_csv(os.path.join(config.SNAPSHOTS_DIR, fname), encoding="utf-8-sig", sep=";")
            except Exception:
                pass
    return dict(sorted(out.items()))


# ── grade geográfica ─────────────────────────────────────────────────────────

GRID_COLS = ["scan_date", "keyword", "cell", "latitude", "longitude", "position", "total_results", "found"]


def save_grid(client_id: str, keyword: str, rows: list[dict]):
    today = date.today().isoformat()
    path = os.path.join(config.GRID_DIR, f"{client_id}_{_slug(keyword)}_grid_{today}.csv")
    df = pd.DataFrame(rows, columns=GRID_COLS)
    df.to_csv(path, **CSV_OPTS)
    return path


def load_last_grid(client_id: str, keyword: str | None = None) -> pd.DataFrame:
    if not os.path.exists(config.GRID_DIR):
        return pd.DataFrame()
    prefix = f"{client_id}_{_slug(keyword)}_grid_" if keyword else f"{client_id}_"
    files = sorted([f for f in os.listdir(config.GRID_DIR) if f.startswith(prefix)], reverse=True)
    if not files:
        return pd.DataFrame()
    return pd.read_csv(os.path.join(config.GRID_DIR, files[0]), encoding="utf-8-sig", sep=";")


# ── estado do checklist (itens concluídos) ───────────────────────────────────

def load_checklist_state(client_id: str) -> dict:
    path = os.path.join(config.CHECKLIST_DIR, f"{client_id}_checklist.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def set_checklist_item(client_id: str, item_key: str, done: bool):
    state = load_checklist_state(client_id)
    if done:
        state[item_key] = date.today().isoformat()
    else:
        state.pop(item_key, None)
    path = os.path.join(config.CHECKLIST_DIR, f"{client_id}_checklist.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    return state
