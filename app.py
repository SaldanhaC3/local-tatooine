import json
import math
import os
import time
from datetime import date

import pandas as pd
from flask import Flask, Response, flash, jsonify, redirect, render_template, request, stream_with_context, url_for

import analyzer
import config
import data_manager
import maps_url
import places_api

config.ensure_dirs()

app = Flask(__name__)
app.secret_key = os.urandom(24)

SERPAPI_MONTHLY_QUOTA = 100


# ── configuração da chave de API (primeiro uso) ─────────────────────────────

@app.before_request
def _require_api_key():
    if request.endpoint in ("configurar", "static") or request.path.startswith("/static/"):
        return
    if not config.API_KEY:
        return redirect(url_for("configurar", next=request.path))


@app.route("/configurar", methods=["GET", "POST"])
def configurar():
    if request.method == "POST":
        key = (request.form.get("api_key") or "").strip()
        if not key:
            flash("Cole sua chave da SerpApi para continuar.", "error")
            return render_template("configurar.html")
        config.save_api_key(key)
        flash("Chave salva com sucesso. A aplicação já está pronta para uso.", "success")
        return redirect(request.args.get("next") or url_for("index"))
    return render_template("configurar.html", has_key=config.has_api_key())


# ── helpers ──────────────────────────────────────────────────────────────────

def _clean(v):
    if isinstance(v, float) and math.isnan(v):
        return None
    return v


def score_color(score):
    if score is None:
        return "muted"
    s = int(float(score))
    if s >= 70:
        return "success"
    elif s >= 40:
        return "warning"
    return "danger"


def get_summaries(client: dict) -> list[dict]:
    cid = client["client_id"]
    keywords = [k.strip() for k in str(client.get("keywords", "")).split("|") if k.strip()]
    history = data_manager.load_history(cid)
    out = []
    for kw in keywords:
        if history.empty:
            out.append({"keyword": kw, "position": None, "score": None, "date": None, "top1_score": None, "score_gap": None})
            continue
        try:
            if "location" in history.columns:
                rows = history[(history["keyword"] == kw) & (history["location"] == "principal")]
            else:
                rows = history[history["keyword"] == kw]
            if rows.empty:
                rows = history[history["keyword"] == kw]
            if rows.empty:
                out.append({"keyword": kw, "position": None, "score": None, "date": None, "top1_score": None, "score_gap": None})
            else:
                last = rows.iloc[-1]
                out.append({
                    "keyword": kw,
                    "position": _clean(last.get("position")),
                    "score": _clean(last.get("score")),
                    "date": _clean(last.get("date")),
                    "top1_score": _clean(last.get("top1_score")),
                    "score_gap": _clean(last.get("score_gap")),
                })
        except Exception as e:
            print(f"Erro ao processar keyword {kw}: {e}")
            out.append({"keyword": kw, "position": None, "score": None, "date": None, "top1_score": None, "score_gap": None})
    return out


def _load_client(client_id):
    df = data_manager.load_clients()
    row = df[df["client_id"] == client_id]
    if row.empty:
        return None
    c = {k: _clean(v) for k, v in row.iloc[0].to_dict().items()}
    c["keywords_list"] = [k.strip() for k in str(c.get("keywords", "")).split("|") if k.strip()]
    return c


app.jinja_env.globals["score_color"] = score_color


# ── dashboard ────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    df = data_manager.load_clients()
    clients = []
    if not df.empty:
        for _, row in df.iterrows():
            c = {k: _clean(v) for k, v in row.to_dict().items()}
            c["keywords_list"] = [k.strip() for k in str(c.get("keywords", "")).split("|") if k.strip()]
            c["summaries"] = get_summaries(c)
            positions = [int(float(s["position"])) for s in c["summaries"] if s["position"] is not None]
            scores = [float(s["score"]) for s in c["summaries"] if s["score"] is not None]
            c["best_position"] = min(positions) if positions else None
            c["avg_score"] = round(sum(scores) / len(scores)) if scores else None
            clients.append(c)
    quota_used = data_manager.searches_this_month()
    return render_template("index.html", clients=clients, quota_used=quota_used, quota_total=SERPAPI_MONTHLY_QUOTA)


# ── cadastro ─────────────────────────────────────────────────────────────────

@app.route("/add-client")
def add_client_page():
    return render_template("add_client.html")


@app.route("/api/find-place", methods=["POST"])
def api_find_place():
    data = request.json or {}
    name = data.get("business_name", "").strip()
    city = data.get("city", "").strip()
    if not name or not city:
        return jsonify({"error": "Nome e cidade obrigatórios"}), 400
    results = places_api.find_place_id(name, city, config.API_KEY)
    return jsonify({"results": results})


@app.route("/api/resolve-url", methods=["POST"])
def api_resolve_url():
    data = request.json or {}
    url = data.get("url", "").strip()
    if not url:
        return jsonify({"error": "Cole a URL do negócio no Google Maps"}), 400
    result = maps_url.resolve_url_to_place(url, config.API_KEY)
    if not result["ok"]:
        return jsonify({"error": result["error"]}), 422
    return jsonify(result)


@app.route("/api/save-client", methods=["POST"])
def api_save_client():
    data = request.json or {}
    for field in ["client_id", "client_name", "place_id", "latitude", "longitude", "keywords", "city"]:
        if not data.get(field):
            return jsonify({"error": f"Campo obrigatório: {field}"}), 400
    data.setdefault("search_radius_meters", config.DEFAULT_SEARCH_RADIUS)
    data["created_at"] = date.today().isoformat()
    data_manager.save_client(data)
    return jsonify({"ok": True, "client_id": data["client_id"]})


# ── página do cliente ────────────────────────────────────────────────────────

@app.route("/client/<client_id>")
def client_detail(client_id):
    c = _load_client(client_id)
    if c is None:
        flash("Cliente não encontrado", "error")
        return redirect(url_for("index"))
    summaries = get_summaries(c)
    try:
        locations = data_manager.load_locations(client_id, float(c["latitude"]), float(c["longitude"]))
    except Exception:
        locations = [{"label": "principal", "latitude": float(c["latitude"]), "longitude": float(c["longitude"])}]
    history = data_manager.load_history(client_id)
    location_labels = []
    if locations:
        location_labels.extend([l["label"] for l in locations])
    if not history.empty and "location" in history.columns:
        location_labels.extend(history["location"].dropna().astype(str).unique().tolist())
    location_labels = sorted(set(location_labels))
    quota_used = data_manager.searches_this_month()
    return render_template(
        "client.html", client=c, summaries=summaries,
        locations=locations, location_labels=location_labels,
        quota_used=quota_used, quota_total=SERPAPI_MONTHLY_QUOTA,
    )


@app.route("/client/<client_id>/update-keywords", methods=["POST"])
def client_update_keywords(client_id):
    data = request.json or {}
    keywords = data.get("keywords", "").strip()
    if not keywords:
        return jsonify({"error": "Informe ao menos uma keyword"}), 400

    df = data_manager.load_clients()
    if df.empty or df[df["client_id"] == client_id].empty:
        return jsonify({"error": "Cliente não encontrado"}), 404

    df.loc[df["client_id"] == client_id, "keywords"] = keywords
    df.to_csv(os.path.join(config.CLIENTS_DIR, "clients.csv"), index=False, encoding="utf-8-sig", sep=";")
    return jsonify({"ok": True})


@app.route("/client/<client_id>/history-data")
def client_history_data(client_id):
    keyword = request.args.get("keyword", "")
    location = request.args.get("location", "principal")
    df = data_manager.load_history(client_id)
    if df.empty or not keyword:
        return jsonify({"labels": [], "positions": [], "scores": []})
    filt = df[(df["keyword"] == keyword) & (df["location"] == location)].sort_values("date")

    def safe(v):
        try:
            f = float(v)
            return None if math.isnan(f) else f
        except Exception:
            return None

    return jsonify({
        "labels": filt["date"].tolist(),
        "positions": [safe(v) for v in filt["position"].tolist()],
        "scores": [safe(v) for v in filt["score"].tolist()],
    })


# ── localizações simuladas ───────────────────────────────────────────────────

@app.route("/client/<client_id>/locations", methods=["POST"])
def client_add_location(client_id):
    label = request.form.get("label", "").strip()
    lat = request.form.get("latitude", "").strip()
    lng = request.form.get("longitude", "").strip()
    if not label or not lat or not lng:
        flash("Preencha nome, latitude e longitude da localização.", "error")
        return redirect(url_for("client_detail", client_id=client_id))
    if label.lower() == "principal":
        flash("'principal' é reservado para o endereço do cliente.", "error")
        return redirect(url_for("client_detail", client_id=client_id))
    try:
        data_manager.save_location(client_id, label, float(lat.replace(",", ".")), float(lng.replace(",", ".")))
        flash(f"Localização '{label}' adicionada.", "info")
    except ValueError:
        flash("Coordenadas inválidas.", "error")
    return redirect(url_for("client_detail", client_id=client_id))


@app.route("/client/<client_id>/locations/delete", methods=["POST"])
def client_delete_location(client_id):
    label = request.form.get("label", "")
    data_manager.delete_location(client_id, label)
    flash(f"Localização '{label}' removida.", "info")
    return redirect(url_for("client_detail", client_id=client_id))


# ── análise (SSE) ────────────────────────────────────────────────────────────

@app.route("/client/<client_id>/run")
def client_run(client_id):
    client = _load_client(client_id)
    if client is None:
        return jsonify({"error": "Cliente não encontrado"}), 404

    keyword_filter = request.args.get("keyword")
    loc_filter = [l for l in request.args.get("locations", "").split(",") if l]

    def generate():
        def ev(msg, type="log"):
            return f"data: {json.dumps({'type': type, 'msg': str(msg)})}\n\n"

        keywords = client["keywords_list"]
        if keyword_filter:
            keywords = [k for k in keywords if k == keyword_filter] or keywords

        all_locations = data_manager.load_locations(client_id, client["latitude"], client["longitude"])
        locations = [l for l in all_locations if not loc_filter or l["label"] in loc_filter] or all_locations

        radius = int(client.get("search_radius_meters") or config.DEFAULT_SEARCH_RADIUS)
        place_id = client["place_id"]
        client_name = client["client_name"]
        report_rows = []
        all_competitors = []
        searches_done = 0

        total_searches = len(keywords) * len(locations)
        yield ev(f"Iniciando análise para {client_name}…", "info")
        yield ev(f"{len(keywords)} keyword(s) × {len(locations)} localização(ões) = {total_searches} busca(s)", "info")

        # enriquecimento do perfil do cliente (place_details) — 1 chamada, dados reais de completude
        yield ev("Lendo o perfil completo do cliente no Google…", "info")
        profile = places_api.get_place_profile(place_id, config.API_KEY)
        if profile:
            data_manager.save_profile(client_id, profile)
            searches_done += 1
            yield ev(
                f"Perfil lido ✓  {profile.get('photo_count', 0)} fotos · "
                f"{profile.get('attribute_count', 0)} atributos · categoria principal: "
                f"'{profile.get('primary_category') or '—'}' · "
                f"{'com' if profile.get('has_posts') else 'sem'} posts",
                "result")
        else:
            yield ev("Perfil completo indisponível — seguindo apenas com os dados da busca.", "warning")

        for loc in locations:
            yield ev(f"📍 Localização: {loc['label']} ({loc['latitude']:.4f}, {loc['longitude']:.4f})", "keyword")

            for i, keyword in enumerate(keywords, 1):
                yield ev(f"Keyword {i}/{len(keywords)}: \"{keyword}\"", "keyword")

                results = places_api.search_places(
                    query=keyword, latitude=loc["latitude"], longitude=loc["longitude"],
                    radius=radius, api_key=config.API_KEY, max_results=config.MAX_RESULTS,
                )
                searches_done += 1
                time.sleep(0.5)

                if not results:
                    yield ev(f"Nenhum resultado retornado para '{keyword}' em {loc['label']}", "warning")
                    continue

                yield ev(f"{len(results)} resultados encontrados.")

                analysis = analyzer.rank_competitors(results, place_id, client_name)
                matched_pid = analysis["matched_place_id"]

                if analysis["matched_by"] == "name":
                    yield ev("Cliente identificado por similaridade de nome (place_id divergente do cadastro)", "warning")

                insights = analyzer.generate_insights(
                    analysis["client_data"],
                    analysis["competitors"],
                )

                pos = analysis["position_client"]
                total = analysis["total_results"]
                cscore = analysis["client_data"]["score"] if analysis["client_data"] else None
                top1 = analysis["top1_score"]
                gap = analysis["score_gap"]

                if pos:
                    yield ev(f"Posição #{pos} de {total}  ·  Score {cscore}/100  ·  Gap {gap:+d} em relação ao #1", "result")
                else:
                    yield ev(f"Cliente NÃO encontrado no top {total}", "warning")

                for insight in insights:
                    yield ev(insight, "insight")

                data_manager.save_snapshot(client_id, keyword, analysis["all_results"], matched_pid, location=loc["label"])
                data_manager.append_history(
                    client_id=client_id, keyword=keyword, position=pos, score=cscore,
                    total_results=total, top1_score=top1, score_gap=gap, location=loc["label"],
                )
                yield ev("Snapshot e histórico salvos ✓", "success")

                all_competitors.extend(analysis["competitors"])
                report_rows.append({
                    "client_id": client_id, "keyword": keyword, "location": loc["label"],
                    "search_date": date.today().isoformat(),
                    "position": pos, "total_results": total,
                    "client_score": cscore, "top1_score": top1,
                    "score_gap": gap, "insights": " | ".join(insights),
                })
                time.sleep(0.5)

        if searches_done:
            data_manager.append_search_log(searches_done)
        if all_competitors:
            data_manager.save_competitors(client_id, all_competitors)
        if report_rows:
            report_path = data_manager.save_report(client_id, report_rows)
            yield ev(f"Relatório exportado: {report_path}", "success")

        used = data_manager.searches_this_month()
        yield ev(f"Buscas usadas este mês: {used}/{SERPAPI_MONTHLY_QUOTA}", "info")
        yield ev("done", "done")

    resp = Response(stream_with_context(generate()), mimetype="text/event-stream")
    resp.headers["X-Accel-Buffering"] = "no"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


# ── análises derivadas (zero custo de API) ───────────────────────────────────

@app.route("/client/<client_id>/share-of-voice")
def client_share_of_voice(client_id):
    client = _load_client(client_id)
    if client is None:
        return jsonify({"error": "Cliente não encontrado"}), 404
    location = request.args.get("location") or None
    snapshots = {
        kw: data_manager.load_last_snapshot(client_id, kw, location)
        for kw in client["keywords_list"]
    }
    sov = analyzer.build_share_of_voice(snapshots, client["place_id"], client["client_name"])
    return jsonify({"share_of_voice": sov[:15]})


@app.route("/client/<client_id>/insights-data")
def client_insights_data(client_id):
    client = _load_client(client_id)
    if client is None:
        return jsonify({"error": "Cliente não encontrado"}), 404

    history = data_manager.load_history(client_id)
    movers = analyzer.compute_movers(history)

    kw_stats = []
    completeness = []
    for kw in client["keywords_list"]:
        snap = data_manager.load_last_snapshot(client_id, kw)
        diff = analyzer.keyword_difficulty(snap)
        pos = None
        if not snap.empty:
            mine = snap[snap["is_client"].astype(str).str.lower().isin(["true", "1", "1.0"])]
            if not mine.empty:
                pos = int(float(mine.iloc[0]["position"]))
            if not completeness:
                completeness = analyzer.completeness_matrix(snap)
        kw_stats.append({
            "keyword": kw,
            "position": pos,
            "difficulty": diff["difficulty"],
            "difficulty_label": diff["label"],
        })

    opportunity = analyzer.best_opportunity(kw_stats)

    return jsonify({
        "movers": movers[:10],
        "keyword_stats": kw_stats,
        "best_opportunity": opportunity,
        "completeness": completeness,
    })


# ── termos dos concorrentes ──────────────────────────────────────────────────

@app.route("/client/<client_id>/competitor-terms")
def client_competitor_terms(client_id):
    client = _load_client(client_id)
    if client is None:
        return jsonify({"error": "Cliente não encontrado"}), 404

    keywords = client["keywords_list"]
    competitor_kws: dict[str, dict] = {}
    all_categories: dict[str, int] = {}
    all_desc_terms: dict[str, int] = {}
    client_categories = set()

    for kw in keywords:
        snap = data_manager.load_last_snapshot(client_id, kw)
        if snap.empty:
            continue

        for _, row in snap.iterrows():
            pid = str(row.get("place_id", ""))
            is_client = str(row.get("is_client", "")).lower() in ("true", "1", "1.0")
            pos = int(float(row.get("position", 99)))
            cats = str(row.get("categories", "")).split("|") if row.get("categories") else []
            cats = [c.replace("_", " ") for c in cats if c and c not in ("establishment", "point_of_interest")]

            if is_client:
                client_categories.update(cats)
                continue

            if pid:
                e = competitor_kws.setdefault(pid, {
                    "business_name": row.get("business_name", ""),
                    "keywords": [],
                    "positions": [],
                })
                e["keywords"].append(kw)
                e["positions"].append(pos)

            if pos <= 5:
                for c in cats:
                    all_categories[c] = all_categories.get(c, 0) + 1

    for kw in keywords:
        snap = data_manager.load_last_snapshot(client_id, kw)
        if snap.empty:
            continue
        for _, row in snap.head(10).iterrows():
            if str(row.get("is_client", "")).lower() in ("true", "1", "1.0"):
                continue
            desc = str(row.get("has_description", ""))
            bname = str(row.get("business_name", "")).lower()
            cats = str(row.get("categories", "")).split("|") if row.get("categories") else []
            for c in cats:
                c = c.replace("_", " ").strip()
                if c and c not in ("establishment", "point of interest") and len(c) > 2:
                    all_desc_terms[c] = all_desc_terms.get(c, 0) + 1

    terms = []
    for pid, e in competitor_kws.items():
        unique_kws = list(dict.fromkeys(e["keywords"]))
        if len(unique_kws) < 1:
            continue
        avg_pos = round(sum(e["positions"]) / len(e["positions"]), 1)
        terms.append({
            "business_name": e["business_name"],
            "keywords": unique_kws,
            "avg_position": avg_pos,
        })
    terms.sort(key=lambda x: (-len(x["keywords"]), x["avg_position"]))

    cat_terms = [
        {"term": t, "count": c, "client_has": t in client_categories}
        for t, c in sorted(all_categories.items(), key=lambda x: -x[1])
    ][:20]

    desc_terms = [
        {"term": t, "count": c}
        for t, c in sorted(all_desc_terms.items(), key=lambda x: -x[1])
        if c >= 2
    ][:20]

    return jsonify({"terms": terms[:15], "category_terms": cat_terms, "description_terms": desc_terms})


# ── sugestão de keywords ────────────────────────────────────────────────────

@app.route("/client/<client_id>/keyword-suggestions")
def client_keyword_suggestions(client_id):
    client = _load_client(client_id)
    if client is None:
        return jsonify({"error": "Cliente não encontrado"}), 404

    monitored = set(k.lower().strip() for k in client["keywords_list"])
    suggestions = analyzer.suggest_keywords(client_id, monitored, data_manager)
    return jsonify({"suggestions": suggestions})


# ── análise de reviews ──────────────────────────────────────────────────────

@app.route("/client/<client_id>/review-analysis")
def client_review_analysis(client_id):
    client = _load_client(client_id)
    if client is None:
        return jsonify({"error": "Cliente não encontrado"}), 404

    analysis = analyzer.review_analysis(client_id, client, data_manager)
    return jsonify(analysis)


# ── heatmap de posicionamento ───────────────────────────────────────────────

@app.route("/client/<client_id>/heatmap-data")
def client_heatmap_data(client_id):
    client = _load_client(client_id)
    if client is None:
        return jsonify({"error": "Cliente não encontrado"}), 404

    locations = data_manager.load_locations(client_id, float(client["latitude"]), float(client["longitude"]))
    history = data_manager.load_history(client_id)
    points = analyzer.heatmap_points(locations, history, client["keywords_list"])
    return jsonify({"points": points})


# ── relatório HTML ──────────────────────────────────────────────────────────

@app.route("/client/<client_id>/report-html")
def client_report_html(client_id):
    client = _load_client(client_id)
    if client is None:
        flash("Cliente não encontrado", "error")
        return redirect(url_for("index"))

    summaries = get_summaries(client)
    locations = data_manager.load_locations(client_id, float(client["latitude"]), float(client["longitude"]))
    snapshots = {
        kw: data_manager.load_last_snapshot(client_id, kw)
        for kw in client["keywords_list"]
    }
    sov = analyzer.build_share_of_voice(snapshots, client["place_id"], client["client_name"])
    review_data = analyzer.review_analysis(client_id, client, data_manager)

    kw_diff = {}
    completeness = []
    for kw in client["keywords_list"]:
        snap = data_manager.load_last_snapshot(client_id, kw)
        diff = analyzer.keyword_difficulty(snap)
        kw_diff[kw] = diff
        if not snap.empty and not completeness:
            completeness = analyzer.completeness_matrix(snap)

    kw_stats = []
    for s in summaries:
        d = kw_diff.get(s["keyword"], {"difficulty": None, "difficulty_label": "—"})
        kw_stats.append({"keyword": s["keyword"], "position": s["position"], "difficulty": d["difficulty"], "difficulty_label": d["label"]})

    opportunity = analyzer.best_opportunity([k for k in kw_stats if k["position"] is not None])
    profile = data_manager.load_profile(client_id)
    checklist = _build_client_checklist(client_id, client)
    grid_df = data_manager.load_last_grid(client_id)
    grid_summary = analyzer.grid_summary(grid_df) if not grid_df.empty else {}

    return render_template(
        "report.html",
        client=client, summaries=summaries, sov=sov[:10],
        kw_stats=kw_stats, completeness=completeness,
        opportunity=opportunity, review_data=review_data,
        report_date=date.today().isoformat(),
        score_color=score_color, kw_diff=kw_diff,
        profile=profile, checklist=checklist, grid_summary=grid_summary,
    )


# ── perfil real do cliente ───────────────────────────────────────────────────

@app.route("/client/<client_id>/profile-data")
def client_profile_data(client_id):
    client = _load_client(client_id)
    if client is None:
        return jsonify({"error": "Cliente não encontrado"}), 404
    return jsonify({"profile": data_manager.load_profile(client_id)})


def _leader_categories(client_id, client, profile):
    """Categorias mais usadas pelos top 5 nas keywords, marcando o que o cliente já tem."""
    counts: dict[str, int] = {}
    client_cats = set(c.strip().lower() for c in (profile.get("all_categories") or []))
    for kw in client["keywords_list"]:
        snap = data_manager.load_last_snapshot(client_id, kw)
        if snap.empty:
            continue
        for _, row in snap.iterrows():
            is_client = str(row.get("is_client", "")).lower() in ("true", "1", "1.0")
            pos = int(float(row.get("position", 99)))
            cats = str(row.get("categories", "")).split("|") if row.get("categories") else []
            cats = [c.replace("_", " ").strip() for c in cats if c and c not in ("establishment", "point_of_interest")]
            if is_client and not client_cats:
                client_cats.update(c.lower() for c in cats)
            if not is_client and pos <= 5:
                for c in cats:
                    counts[c] = counts.get(c, 0) + 1
    return [
        {"term": t, "count": c, "client_has": t.lower() in client_cats}
        for t, c in sorted(counts.items(), key=lambda x: -x[1])
    ]


# ── velocidade de avaliações ─────────────────────────────────────────────────

@app.route("/client/<client_id>/review-velocity")
def client_review_velocity(client_id):
    client = _load_client(client_id)
    if client is None:
        return jsonify({"error": "Cliente não encontrado"}), 404

    per_date: dict[str, list] = {}
    for kw in client["keywords_list"]:
        for d, df in data_manager.load_snapshots_over_time(client_id, kw).items():
            per_date.setdefault(d, []).append(df)

    combined = {}
    for d, frames in per_date.items():
        cat = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["place_id"], keep="first")
        combined[d] = cat

    return jsonify(analyzer.review_velocity(combined))


# ── checklist de otimização ──────────────────────────────────────────────────

def _build_client_checklist(client_id, client):
    profile = data_manager.load_profile(client_id)
    review_data = analyzer.review_analysis(client_id, client, data_manager)

    kw_stats = []
    for kw in client["keywords_list"]:
        snap = data_manager.load_last_snapshot(client_id, kw)
        diff = analyzer.keyword_difficulty(snap)
        pos = None
        if not snap.empty:
            mine = snap[snap["is_client"].astype(str).str.lower().isin(["true", "1", "1.0"])]
            if not mine.empty:
                pos = int(float(mine.iloc[0]["position"]))
        kw_stats.append({"keyword": kw, "position": pos, "difficulty": diff["difficulty"], "difficulty_label": diff["label"]})

    leader_categories = _leader_categories(client_id, client, profile)
    state = data_manager.load_checklist_state(client_id)
    return analyzer.build_checklist(client, profile, review_data, kw_stats, leader_categories, {}, state)


@app.route("/client/<client_id>/checklist", methods=["GET", "POST"])
def client_checklist(client_id):
    client = _load_client(client_id)
    if client is None:
        return jsonify({"error": "Cliente não encontrado"}), 404

    if request.method == "POST":
        data = request.json or {}
        key = data.get("key")
        if not key:
            return jsonify({"error": "key obrigatória"}), 400
        data_manager.set_checklist_item(client_id, key, bool(data.get("done")))
        return jsonify({"ok": True})

    return jsonify(_build_client_checklist(client_id, client))


# ── grade geográfica (geo-grid, SSE) ─────────────────────────────────────────

GRID_SEARCH_RADIUS = 800  # raio por célula (define o zoom da busca)


@app.route("/client/<client_id>/geo-grid")
def client_geo_grid(client_id):
    client = _load_client(client_id)
    if client is None:
        return jsonify({"error": "Cliente não encontrado"}), 404

    def _int_arg(name, default):
        try:
            return int(request.args.get(name) or default)
        except (TypeError, ValueError):
            return default

    keyword = request.args.get("keyword") or (client["keywords_list"][0] if client["keywords_list"] else "")
    size = max(3, min(_int_arg("size", 5), 7))
    span = max(500, min(_int_arg("span", 2500), 8000))
    lat, lng = float(client["latitude"]), float(client["longitude"])
    place_id = client["place_id"]
    client_name = client["client_name"]

    def generate():
        def ev(msg, type="log"):
            return f"data: {json.dumps({'type': type, 'msg': str(msg)})}\n\n"

        points = analyzer.generate_grid(lat, lng, size, span)
        n = len(points)
        yield ev(f"Scan geográfico de \"{keyword}\" — grade {int(n**0.5)}×{int(n**0.5)} ({n} pontos, raio {span}m)", "info")

        rows = []
        for i, pt in enumerate(points, 1):
            results = places_api.search_places(
                query=keyword, latitude=pt["latitude"], longitude=pt["longitude"],
                radius=GRID_SEARCH_RADIUS, api_key=config.API_KEY, max_results=config.MAX_RESULTS,
            )
            analysis = analyzer.rank_competitors(results, place_id, client_name)
            pos = analysis["position_client"]
            total = analysis["total_results"]
            found = pos is not None
            rows.append({
                "scan_date": date.today().isoformat(), "keyword": keyword, "cell": pt["cell"],
                "latitude": pt["latitude"], "longitude": pt["longitude"],
                "position": pos, "total_results": total, "found": found,
            })
            tag = f"#{pos}" if found else "fora"
            cell_payload = json.dumps({
                "type": "cell",
                "cell": {"latitude": pt["latitude"], "longitude": pt["longitude"],
                         "position": pos, "found": found, "is_center": pt["is_center"]},
            })
            yield f"data: {cell_payload}\n\n"
            yield ev(f"Ponto {i}/{n} ({pt['latitude']:.4f}, {pt['longitude']:.4f}): {tag}", "log")
            time.sleep(0.4)

        data_manager.save_grid(client_id, keyword, rows)
        data_manager.append_search_log(n)

        summary = analyzer.grid_summary(pd.DataFrame(rows))
        yield ev(
            f"Cobertura top 10: {summary.get('coverage_pct', 0)}%  ·  "
            f"verde {summary.get('green', 0)} · amarelo {summary.get('yellow', 0)} · "
            f"vermelho {summary.get('red', 0)} · fora {summary.get('absent', 0)}",
            "result")
        used = data_manager.searches_this_month()
        yield ev(f"Buscas usadas este mês: {used}/{SERPAPI_MONTHLY_QUOTA}", "info")
        yield ev("done", "done")

    resp = Response(stream_with_context(generate()), mimetype="text/event-stream")
    resp.headers["X-Accel-Buffering"] = "no"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.route("/client/<client_id>/geo-grid-data")
def client_geo_grid_data(client_id):
    client = _load_client(client_id)
    if client is None:
        return jsonify({"error": "Cliente não encontrado"}), 404
    keyword = request.args.get("keyword")
    df = data_manager.load_last_grid(client_id, keyword)
    if df.empty:
        return jsonify({"points": [], "summary": {}})

    points = []
    for _, r in df.iterrows():
        found = str(r.get("found", "")).lower() in ("true", "1", "1.0")
        pos = None
        if found:
            try:
                pos = int(float(r.get("position")))
            except (TypeError, ValueError):
                pos = None
        points.append({
            "latitude": float(r["latitude"]), "longitude": float(r["longitude"]),
            "position": pos, "found": found,
        })
    return jsonify({
        "points": points,
        "summary": analyzer.grid_summary(df),
        "keyword": str(df.iloc[0]["keyword"]) if not df.empty else None,
        "scan_date": str(df.iloc[0]["scan_date"]) if not df.empty else None,
    })


# ── remoção ──────────────────────────────────────────────────────────────────

@app.route("/client/<client_id>/delete", methods=["POST"])
def client_delete(client_id):
    df = data_manager.load_clients()
    df = df[df["client_id"] != client_id]
    df.to_csv(os.path.join(config.CLIENTS_DIR, "clients.csv"), index=False, encoding="utf-8-sig", sep=";")
    flash("Cliente removido com sucesso.", "info")
    return redirect(url_for("index"))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    # Escuta apenas em localhost: a aplicação guarda a chave de API e dados de
    # clientes, e não deve ficar acessível a outras máquinas da rede (Wi-Fi de
    # coworking, por exemplo). O debugger do Werkzeug fica desligado porque
    # permite execução de código remoto; ative apenas conscientemente em
    # desenvolvimento com TATOOINE_DEBUG=1.
    debug = os.environ.get("TATOOINE_DEBUG") == "1"
    host = os.environ.get("HOST", "127.0.0.1")
    app.run(host=host, port=port, debug=debug)
