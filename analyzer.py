import difflib
import math
import re
import unicodedata
from datetime import datetime


def _norm_name(s: str) -> str:
    nfkd = unicodedata.normalize("NFKD", s or "")
    ascii_str = nfkd.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9 ]+", "", ascii_str.lower()).strip()


def calculate_score(place_data: dict) -> int:
    score = 0

    # 1. Volume de avaliações (25 pts)
    reviews = place_data.get("userRatingCount") or 0
    if reviews >= 200:
        score += 25
    elif reviews >= 100:
        score += 20
    elif reviews >= 50:
        score += 15
    elif reviews >= 10:
        score += 10
    elif reviews >= 1:
        score += 5

    # 2. Nota média (20 pts)
    rating = place_data.get("rating")
    if rating:
        score += round((rating / 5.0) * 20)

    # 3. Completude do perfil (30 pts)
    if place_data.get("websiteUri"):
        score += 8
    if place_data.get("regularOpeningHours"):
        score += 8
    photos = place_data.get("photos")
    if photos and len(photos) > 0:
        score += 7
    summary = place_data.get("editorialSummary")
    if summary and (summary.get("text") or summary.get("languageCode")):
        score += 7

    # 4. Variedade de categorias (10 pts)
    types = place_data.get("types") or []
    non_generic = [t for t in types if t not in ("establishment", "point_of_interest")]
    if len(non_generic) >= 3:
        score += 10
    elif len(non_generic) == 2:
        score += 7
    elif len(non_generic) >= 1:
        score += 4

    # 5. Status ativo (15 pts)
    if place_data.get("businessStatus") == "OPERATIONAL":
        score += 15

    return min(score, 100)


def _extract_place_info(place: dict) -> dict:
    name_obj = place.get("displayName") or {}
    name = name_obj.get("text", "Desconhecido") if isinstance(name_obj, dict) else str(name_obj)

    summary = place.get("editorialSummary") or {}
    has_description = bool(summary.get("text")) if isinstance(summary, dict) else False

    return {
        "place_id": place.get("id", ""),
        "business_name": name,
        "rating": place.get("rating"),
        "review_count": place.get("userRatingCount") or 0,
        "has_website": bool(place.get("websiteUri")),
        "has_hours": bool(place.get("regularOpeningHours")),
        "has_photos": bool(place.get("photos")),
        "has_description": has_description,
        "categories": "|".join(place.get("types") or []),
        "address": place.get("formattedAddress", ""),
        "business_status": place.get("businessStatus", ""),
        "score": calculate_score(place),
    }


def rank_competitors(results_list: list[dict], client_place_id: str, client_name: str = "") -> dict:
    enriched = [_extract_place_info(p) for p in results_list]

    position_client = None
    client_data = None
    matched_by = None

    for i, item in enumerate(enriched):
        if item["place_id"] == client_place_id:
            position_client = i + 1
            client_data = item
            matched_by = "place_id"
            break

    if client_data is None and client_name:
        target = _norm_name(client_name)
        best_ratio, best_idx = 0.0, None
        for i, item in enumerate(enriched):
            cand = _norm_name(item["business_name"])
            ratio = difflib.SequenceMatcher(None, target, cand).ratio()
            if target and cand and (target in cand or cand in target):
                ratio = max(ratio, 0.9)
            if ratio > best_ratio:
                best_ratio, best_idx = ratio, i
        if best_idx is not None and best_ratio >= 0.85:
            position_client = best_idx + 1
            client_data = enriched[best_idx]
            matched_by = "name"

    matched_place_id = client_data["place_id"] if client_data else client_place_id
    competitors = [it for it in enriched if it["place_id"] != matched_place_id]

    top1_score = enriched[0]["score"] if enriched else 0
    client_score = client_data["score"] if client_data else None
    score_gap = (client_score - top1_score) if client_score is not None else None

    return {
        "position_client": position_client,
        "total_results": len(enriched),
        "all_results": enriched,
        "competitors": competitors,
        "client_data": client_data,
        "top1_score": top1_score,
        "score_gap": score_gap,
        "matched_by": matched_by,
        "matched_place_id": matched_place_id,
    }


def generate_insights(client_data: dict | None, competitors_data: list[dict]) -> list[str]:
    if not client_data:
        return ["⚠ Cliente não encontrado nos resultados — pode estar fora do top 20"]

    insights = []
    top3 = competitors_data[:3]

    if not top3:
        return insights

    avg_reviews = sum(c["review_count"] for c in top3) / len(top3)
    client_reviews = client_data["review_count"]
    if avg_reviews > client_reviews:
        diff = round(avg_reviews - client_reviews)
        insights.append(f"⚠ Concorrentes do top 3 têm em média {diff} avaliações a mais que você ({client_reviews})")
    else:
        insights.append(f"✓ Você tem mais avaliações que a média do top 3 ({client_reviews} vs {round(avg_reviews)})")

    client_rating = client_data.get("rating") or 0
    top3_with_rating = [c for c in top3 if c.get("rating")]
    if top3_with_rating:
        avg_rating = sum(c["rating"] for c in top3_with_rating) / len(top3_with_rating)
        diff = round(avg_rating - client_rating, 1)
        if diff > 0.1:
            insights.append(f"⚠ Sua nota está {diff} abaixo da média do top 3 ({client_rating} vs {round(avg_rating, 1)})")
        else:
            insights.append(f"✓ Nota competitiva — você está apenas {abs(diff)} abaixo da média do top 3")

    for field, label in [("has_hours", "horário de funcionamento"), ("has_website", "website"), ("has_description", "descrição")]:
        top3_have = sum(1 for c in top3 if c.get(field))
        if not client_data.get(field) and top3_have > 0:
            insights.append(f"⚠ Seu perfil não tem {label} cadastrado — {top3_have} do top 3 têm")

    if not client_data.get("has_photos"):
        insights.append("⚠ Seu perfil não tem fotos — adicionar fotos pode melhorar o posicionamento")

    return insights


# ── análises setoriais (zero custo de API — usam snapshots salvos) ──────────

def build_share_of_voice(snapshots_by_kw: dict, client_place_id: str, client_name: str = "") -> list[dict]:
    """snapshots_by_kw: {keyword: DataFrame do último snapshot}.
    Agrega por negócio: cobertura de keywords, posição média, melhor posição, score médio."""
    total_kws = len(snapshots_by_kw)
    agg: dict[str, dict] = {}
    target = _norm_name(client_name)

    for kw, df in snapshots_by_kw.items():
        if df is None or df.empty:
            continue
        for _, row in df.iterrows():
            pid = str(row.get("place_id", ""))
            if not pid:
                continue
            e = agg.setdefault(pid, {
                "place_id": pid,
                "business_name": row.get("business_name", ""),
                "positions": [],
                "scores": [],
                "keywords": [],
            })
            try:
                e["positions"].append(int(float(row.get("position"))))
            except (TypeError, ValueError):
                pass
            try:
                e["scores"].append(float(row.get("score")))
            except (TypeError, ValueError):
                pass
            e["keywords"].append(kw)

    out = []
    for pid, e in agg.items():
        is_client = pid == client_place_id or (
            target and _norm_name(e["business_name"]) and (
                target in _norm_name(e["business_name"]) or _norm_name(e["business_name"]) in target
            )
        )
        n_kws = len(set(e["keywords"]))
        out.append({
            "place_id": pid,
            "business_name": e["business_name"],
            "keywords_count": n_kws,
            "keywords_total": total_kws,
            "coverage_pct": round(n_kws / total_kws * 100) if total_kws else 0,
            "avg_position": round(sum(e["positions"]) / len(e["positions"]), 1) if e["positions"] else None,
            "best_position": min(e["positions"]) if e["positions"] else None,
            "avg_score": round(sum(e["scores"]) / len(e["scores"])) if e["scores"] else None,
            "is_client": bool(is_client),
        })

    out.sort(key=lambda x: (-x["keywords_count"], x["avg_position"] if x["avg_position"] is not None else 99))
    return out


def compute_movers(history_df) -> list[dict]:
    """Compara as duas últimas execuções por (keyword, location): delta de posição."""
    if history_df is None or history_df.empty:
        return []
    df = history_df.copy()
    if "location" not in df.columns:
        df["location"] = "principal"
    movers = []
    for (kw, loc), grp in df.groupby(["keyword", "location"]):
        grp = grp.sort_values("date")
        if len(grp) < 2:
            continue
        prev, curr = grp.iloc[-2], grp.iloc[-1]
        try:
            p_prev, p_curr = int(float(prev["position"])), int(float(curr["position"]))
        except (TypeError, ValueError):
            continue
        delta = p_prev - p_curr  # positivo = subiu
        if delta != 0:
            movers.append({
                "keyword": kw,
                "location": loc,
                "from": p_prev,
                "to": p_curr,
                "delta": delta,
            })
    movers.sort(key=lambda m: -abs(m["delta"]))
    return movers


def completeness_matrix(snapshot_df, limit: int = 10) -> list[dict]:
    """Grade ✓/✗ de completude de perfil para o top N do snapshot."""
    if snapshot_df is None or snapshot_df.empty:
        return []
    rows = []
    for _, r in snapshot_df.head(limit).iterrows():
        def _b(v):
            return str(v).strip().lower() in ("true", "1", "1.0")
        rows.append({
            "position": int(float(r["position"])),
            "business_name": r.get("business_name", ""),
            "is_client": _b(r.get("is_client")),
            "has_website": _b(r.get("has_website")),
            "has_hours": _b(r.get("has_hours")),
            "has_photos": _b(r.get("has_photos")),
            "has_description": _b(r.get("has_description")),
        })
    return rows


def keyword_difficulty(snapshot_df) -> dict:
    """0–100 a partir do top 3: score médio, volume de reviews e rating."""
    if snapshot_df is None or snapshot_df.empty:
        return {"difficulty": None, "label": "—"}
    top3 = snapshot_df.head(3)
    try:
        avg_score = float(top3["score"].astype(float).mean())
        avg_reviews = float(top3["review_count"].astype(float).mean())
        avg_rating = float(top3["rating"].astype(float).fillna(0).mean())
    except Exception:
        return {"difficulty": None, "label": "—"}

    review_factor = min(avg_reviews / 300.0, 1.0) * 30
    score_factor = (avg_score / 100.0) * 50
    rating_factor = (avg_rating / 5.0) * 20
    diff = round(review_factor + score_factor + rating_factor)
    label = "Fácil" if diff < 40 else ("Médio" if diff < 65 else "Difícil")
    return {"difficulty": diff, "label": label}


def best_opportunity(kw_stats: list[dict]) -> dict | None:
    """kw_stats: [{keyword, position, difficulty}]. Melhor oportunidade =
    pior posição combinada com menor dificuldade."""
    candidates = [
        k for k in kw_stats
        if k.get("difficulty") is not None and k.get("position") is not None and k["position"] > 1
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda k: (k["position"] - 1) * (100 - k["difficulty"]))


def suggest_keywords(client_id: str, monitored: set[str], dm) -> list[dict]:
    """Suggest new keywords based on competitor names, categories, and business titles."""
    candidate_terms: dict[str, dict] = {}

    for kw in monitored:
        snap = dm.load_last_snapshot(client_id, kw)
        if snap is None or snap.empty:
            continue
        for _, row in snap.head(10).iterrows():
            if str(row.get("is_client", "")).lower() in ("true", "1", "1.0"):
                continue

            bname = str(row.get("business_name", ""))
            cats = str(row.get("categories", "")).split("|") if row.get("categories") else []
            pos = int(float(row.get("position", 99)))

            for cat in cats:
                term = cat.replace("_", " ").strip().lower()
                if not term or term in ("establishment", "point of interest") or len(term) < 4:
                    continue
                if term in monitored:
                    continue
                e = candidate_terms.setdefault(term, {"term": term, "source": "category", "count": 0, "competitors": set(), "best_pos": 99})
                e["count"] += 1
                e["competitors"].add(bname[:40])
                e["best_pos"] = min(e["best_pos"], pos)

            name_parts = _extract_service_terms(bname)
            for part in name_parts:
                if part in monitored or len(part) < 4:
                    continue
                e = candidate_terms.setdefault(part, {"term": part, "source": "name", "count": 0, "competitors": set(), "best_pos": 99})
                e["count"] += 1
                e["competitors"].add(bname[:40])
                e["best_pos"] = min(e["best_pos"], pos)

    suggestions = []
    for t in candidate_terms.values():
        if t["count"] < 2:
            continue
        suggestions.append({
            "term": t["term"],
            "source": t["source"],
            "count": t["count"],
            "competitors": list(t["competitors"])[:5],
            "best_competitor_pos": t["best_pos"],
        })

    suggestions.sort(key=lambda x: (-x["count"], x["best_competitor_pos"]))
    return suggestions[:15]


def _extract_service_terms(business_name: str) -> list[str]:
    """Extract potential service terms from business names like 'Studio X | Brow Lamination | Design'."""
    parts = re.split(r"[|·\-–—]", business_name)
    terms = []
    for p in parts:
        p = _norm_name(p).strip()
        if p and len(p) >= 4 and not any(skip in p for skip in ("ltda", "eireli", "me ", "cnpj")):
            terms.append(p)
    return terms


def review_analysis(client_id: str, client: dict, dm) -> dict:
    """Analyze review counts across competitors and suggest a monthly goal."""
    keywords = [k.strip() for k in str(client.get("keywords", "")).split("|") if k.strip()]
    client_reviews = 0
    client_rating = 0.0
    client_found = False
    competitor_reviews = []
    top3_reviews = []

    for kw in keywords:
        snap = dm.load_last_snapshot(client_id, kw)
        if snap is None or snap.empty:
            continue

        for _, row in snap.iterrows():
            is_client = str(row.get("is_client", "")).lower() in ("true", "1", "1.0")
            reviews = int(float(row.get("review_count", 0) or 0))
            rating = float(row.get("rating", 0) or 0)
            pos = int(float(row.get("position", 99)))

            if is_client and not client_found:
                client_reviews = reviews
                client_rating = rating
                client_found = True
            elif not is_client:
                competitor_reviews.append({
                    "business_name": row.get("business_name", ""),
                    "review_count": reviews,
                    "rating": rating,
                    "position": pos,
                })
                if pos <= 3:
                    top3_reviews.append(reviews)

    seen = set()
    unique_competitors = []
    for c in competitor_reviews:
        key = c["business_name"]
        if key not in seen:
            seen.add(key)
            unique_competitors.append(c)
    unique_competitors.sort(key=lambda x: -x["review_count"])

    avg_top3 = round(sum(top3_reviews) / len(top3_reviews)) if top3_reviews else 0
    avg_all = round(sum(c["review_count"] for c in unique_competitors) / len(unique_competitors)) if unique_competitors else 0

    gap_to_top3 = max(0, avg_top3 - client_reviews)
    monthly_goal = max(4, round(gap_to_top3 / 6)) if gap_to_top3 > 0 else 4

    review_brackets = [0, 0, 0, 0]
    for c in unique_competitors:
        r = c["review_count"]
        if r >= 200:
            review_brackets[3] += 1
        elif r >= 100:
            review_brackets[2] += 1
        elif r >= 50:
            review_brackets[1] += 1
        else:
            review_brackets[0] += 1

    return {
        "client_reviews": client_reviews,
        "client_rating": client_rating,
        "avg_top3_reviews": avg_top3,
        "avg_all_reviews": avg_all,
        "gap_to_top3": gap_to_top3,
        "monthly_goal": monthly_goal,
        "months_to_parity": round(gap_to_top3 / monthly_goal) if monthly_goal > 0 and gap_to_top3 > 0 else 0,
        "top_competitors": unique_competitors[:10],
        "review_brackets": {
            "under_50": review_brackets[0],
            "50_100": review_brackets[1],
            "100_200": review_brackets[2],
            "over_200": review_brackets[3],
        },
    }


def heatmap_points(locations: list[dict], history_df, keywords: list[str]) -> list[dict]:
    """Build heatmap data: avg position per location across all keywords."""
    if history_df is None or history_df.empty:
        return []

    points = []
    for loc in locations:
        label = loc["label"]
        if "location" in history_df.columns:
            rows = history_df[history_df["location"] == label]
        else:
            if label != "principal":
                continue
            rows = history_df

        if rows.empty:
            continue

        latest_date = rows["date"].max()
        latest = rows[rows["date"] == latest_date]
        positions = []
        for _, r in latest.iterrows():
            try:
                positions.append(int(float(r["position"])))
            except (TypeError, ValueError):
                pass

        if not positions:
            continue

        avg_pos = round(sum(positions) / len(positions), 1)
        best_pos = min(positions)

        if avg_pos <= 3:
            color = "green"
        elif avg_pos <= 10:
            color = "yellow"
        else:
            color = "red"

        points.append({
            "label": label,
            "latitude": loc["latitude"],
            "longitude": loc["longitude"],
            "avg_position": avg_pos,
            "best_position": best_pos,
            "keywords_tracked": len(positions),
            "color": color,
        })

    return points


# ── velocidade de avaliações ─────────────────────────────────────────────────

def review_velocity(per_date_frames: dict) -> dict:
    """per_date_frames: {data_iso: DataFrame com place_id, business_name, review_count, is_client}.
    Calcula o ganho de avaliações por negócio entre a primeira e a última data com dados."""
    dates = sorted(per_date_frames.keys())
    if len(dates) < 2:
        return {"available": False, "dates": dates}

    series: dict[str, dict] = {}
    for d in dates:
        df = per_date_frames[d]
        if df is None or df.empty:
            continue
        for _, row in df.iterrows():
            pid = str(row.get("place_id", ""))
            if not pid:
                continue
            try:
                rc = int(float(row.get("review_count", 0) or 0))
            except (TypeError, ValueError):
                rc = 0
            e = series.setdefault(pid, {
                "place_id": pid,
                "business_name": row.get("business_name", ""),
                "is_client": str(row.get("is_client", "")).lower() in ("true", "1", "1.0"),
                "by_date": {},
            })
            e["by_date"][d] = rc
            if str(row.get("is_client", "")).lower() in ("true", "1", "1.0"):
                e["is_client"] = True

    first_d, last_d = dates[0], dates[-1]
    try:
        days = (datetime.fromisoformat(last_d) - datetime.fromisoformat(first_d)).days or 1
    except Exception:
        days = 1

    movers = []
    client_row = None
    for pid, e in series.items():
        bd = e["by_date"]
        ds = sorted(bd.keys())
        if len(ds) < 2:
            continue
        gained = bd[ds[-1]] - bd[ds[0]]
        per_month = round(gained / days * 30, 1)
        rec = {
            "business_name": e["business_name"],
            "is_client": e["is_client"],
            "gained": gained,
            "per_month": per_month,
            "current": bd[ds[-1]],
            "from": bd[ds[0]],
        }
        if e["is_client"]:
            client_row = rec
        else:
            movers.append(rec)

    movers.sort(key=lambda x: -x["gained"])
    return {
        "available": True,
        "period_days": days,
        "first_date": first_d,
        "last_date": last_d,
        "client": client_row,
        "competitors": movers[:10],
    }


# ── grade geográfica ─────────────────────────────────────────────────────────

def generate_grid(center_lat: float, center_lng: float, size: int, radius_m: int) -> list[dict]:
    """Gera uma grade size×size de pontos centrada no negócio, cobrindo radius_m em cada direção."""
    size = max(3, min(size, 7))
    if size % 2 == 0:
        size += 1
    half = (size - 1) // 2
    step_m = radius_m / half if half else radius_m

    lat_deg_per_m = 1.0 / 111_320.0
    lng_deg_per_m = 1.0 / (111_320.0 * max(0.1, math.cos(math.radians(center_lat))))

    points = []
    for r in range(-half, half + 1):
        for c in range(-half, half + 1):
            lat = center_lat + (r * step_m * lat_deg_per_m)
            lng = center_lng + (c * step_m * lng_deg_per_m)
            points.append({
                "cell": f"{r + half}-{c + half}",
                "row": r + half,
                "col": c + half,
                "latitude": round(lat, 6),
                "longitude": round(lng, 6),
                "is_center": r == 0 and c == 0,
            })
    return points


def grid_summary(grid_df) -> dict:
    """Resumo do último scan: % verde/amarelo/vermelho/ausente e posição média."""
    if grid_df is None or grid_df.empty:
        return {}
    positions = []
    green = yellow = red = absent = 0
    for _, r in grid_df.iterrows():
        found = str(r.get("found", "")).lower() in ("true", "1", "1.0")
        if not found:
            absent += 1
            continue
        try:
            p = int(float(r.get("position")))
        except (TypeError, ValueError):
            absent += 1
            continue
        positions.append(p)
        if p <= 3:
            green += 1
        elif p <= 10:
            yellow += 1
        else:
            red += 1
    total = len(grid_df)
    return {
        "total_cells": total,
        "green": green, "yellow": yellow, "red": red, "absent": absent,
        "green_pct": round(green / total * 100) if total else 0,
        "avg_position": round(sum(positions) / len(positions), 1) if positions else None,
        "coverage_pct": round((green + yellow) / total * 100) if total else 0,
    }


# ── checklist de otimização ──────────────────────────────────────────────────

def build_checklist(client: dict, profile: dict, review_data: dict,
                    kw_stats: list[dict], leader_categories: list[dict],
                    completeness_self: dict, state: dict) -> dict:
    """Gera itens acionáveis priorizados por impacto×esforço a partir dos dados já coletados.
    state: {item_key: done_date}."""
    items = []

    def add(key, title, detail, category, impact, effort):
        items.append({
            "key": key, "title": title, "detail": detail, "category": category,
            "impact": impact, "effort": effort,
            "priority": impact * 3 - effort,
            "done": key in state, "done_date": state.get(key),
        })

    has_profile = bool(profile)

    # ── Prominência: avaliações ──
    if review_data and review_data.get("gap_to_top3", 0) > 0:
        add("reviews_goal",
            f"Conseguir {review_data['monthly_goal']} avaliações por mês",
            f"Você tem {review_data['client_reviews']} avaliações; a média do top 3 é {review_data['avg_top3_reviews']}. "
            f"Nesse ritmo você alcança a média em ~{review_data['months_to_parity']} meses. Peça avaliação no fim de cada atendimento.",
            "Avaliações", 3, 2)

    # ── Perfil real (place_details) ──
    if has_profile:
        if not profile.get("has_description"):
            add("profile_description",
                "Escrever a descrição do negócio (GBP)",
                "Seu perfil não tem descrição. Use suas keywords principais de forma natural — ajuda na relevância.",
                "Perfil", 2, 1)
        if not profile.get("has_website"):
            add("profile_website", "Adicionar site ou link de agendamento",
                "Perfil sem site cadastrado. Mesmo um link do Instagram/WhatsApp/agenda conta.", "Perfil", 2, 1)
        if not profile.get("has_phone"):
            add("profile_phone", "Cadastrar telefone de contato",
                "Perfil sem telefone — prejudica conversão e confiança.", "Perfil", 2, 1)
        if not profile.get("has_hours"):
            add("profile_hours", "Definir horário de funcionamento",
                "Sem horário cadastrado o Google reduz a exibição do perfil.", "Perfil", 3, 1)
        if not profile.get("has_posts"):
            add("profile_posts", "Publicar posts no Google (semanal)",
                "Você não tem posts ativos. Postar promoções/novidades toda semana é um sinal de atividade subutilizado.",
                "Perfil", 2, 2)
        pc = profile.get("photo_count", 0)
        if pc < 10:
            add("profile_photos",
                f"Adicionar mais fotos (você tem ~{pc})",
                "Perfis com muitas fotos recentes convertem e ranqueiam melhor. Mire em 20+ fotos reais do espaço/trabalhos.",
                "Perfil", 2, 1)
        ac = profile.get("attribute_count", 0)
        if ac < 8:
            add("profile_attributes",
                "Preencher mais atributos do perfil",
                f"Você tem ~{ac} atributos. Marque formas de pagamento, acessibilidade, agendamento, comodidades — completa a relevância.",
                "Perfil", 1, 1)

    # ── Categoria primária vs líderes ──
    if has_profile and leader_categories:
        my_primary = (profile.get("primary_category") or "").strip().lower()
        top_cat = leader_categories[0]
        top_cat_name = top_cat["term"]
        if my_primary and top_cat_name.lower() != my_primary:
            add("primary_category",
                f"Avaliar categoria primária '{top_cat_name}'",
                f"Sua categoria primária é '{profile.get('primary_category')}'. A mais usada pelos líderes é "
                f"'{top_cat_name}' ({top_cat['count']} ocorrências). A categoria primária é o sinal de relevância nº1.",
                "Relevância", 3, 1)

    # ── Categorias/serviços que os líderes têm e você não ──
    if has_profile and leader_categories:
        mine = set(c.strip().lower() for c in (profile.get("all_categories") or []))
        for lc in leader_categories[:8]:
            if lc.get("client_has"):
                continue
            term = lc["term"]
            if term.strip().lower() in mine:
                continue
            add(f"add_category_{_norm_name(term).replace(' ', '_')}",
                f"Considerar adicionar serviço/categoria: '{term}'",
                f"{lc['count']} concorrente(s) bem posicionados usam '{term}' e você não. Adicione como categoria secundária ou serviço se fizer sentido.",
                "Relevância", 2, 1)

    # ── Oportunidade de keyword ──
    opp = best_opportunity([k for k in kw_stats if k.get("position") is not None])
    if opp:
        add("keyword_opportunity",
            f"Focar na keyword '{opp['keyword']}'",
            f"Você está em #{opp['position']} e a dificuldade é {opp['difficulty_label']} ({opp['difficulty']}/100) — "
            f"melhor relação esforço/retorno. Use o termo no nome do negócio (se couber), na descrição e nos posts.",
            "Relevância", 3, 2)

    items.sort(key=lambda x: (x["done"], -x["priority"], x["effort"]))
    total = len(items)
    done = sum(1 for i in items if i["done"])
    return {
        "items": items,
        "total": total,
        "done": done,
        "progress_pct": round(done / total * 100) if total else 0,
        "has_profile": has_profile,
    }


def rating_percentile(snapshot_df, client_place_id: str) -> int | None:
    if snapshot_df is None or snapshot_df.empty:
        return None
    df = snapshot_df.dropna(subset=["rating"])
    if df.empty:
        return None
    client_rows = df[df["place_id"] == client_place_id]
    if client_rows.empty:
        return None
    client_rating = float(client_rows.iloc[0]["rating"])
    ratings = df["rating"].astype(float)
    below = (ratings < client_rating).sum()
    return round(below / len(ratings) * 100)
