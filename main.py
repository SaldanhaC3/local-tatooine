import argparse
import time
from datetime import date
from colorama import init, Fore, Style

import config
import places_api
import analyzer
import data_manager
import reporter

init(autoreset=True)


def cmd_add_client(args):
    config.validate_api_key()
    config.ensure_dirs()

    print(f"\n{Fore.CYAN}=== Cadastrar Novo Cliente ==={Style.RESET_ALL}")
    business_name = input("Nome do negócio (como aparece no Google): ").strip()
    city = input("Cidade: ").strip()

    print(f"\nBuscando '{business_name}' em '{city}'...")
    candidates = places_api.find_place_id(business_name, city, config.API_KEY)

    if not candidates:
        print(f"{Fore.RED}Nenhum resultado encontrado. Verifique o nome e tente novamente.{Style.RESET_ALL}")
        return

    print()
    for i, p in enumerate(candidates):
        name_obj = p.get("displayName") or {}
        name = name_obj.get("text", "?") if isinstance(name_obj, dict) else str(name_obj)
        addr = p.get("formattedAddress", "")
        pid = p.get("id", "")
        print(f"  [{i+1}] {name}")
        print(f"       {addr}")
        print(f"       Place ID: {pid}")

    choice = input("\nDigite o número do negócio correto (ou 0 para cancelar): ").strip()
    if choice == "0" or not choice.isdigit():
        print("Cancelado.")
        return

    idx = int(choice) - 1
    if idx < 0 or idx >= len(candidates):
        print("Opção inválida.")
        return

    selected = candidates[idx]
    place_id = selected.get("id", "")
    name_obj = selected.get("displayName") or {}
    client_name = name_obj.get("text", business_name) if isinstance(name_obj, dict) else business_name

    keywords_raw = input("\nKeywords para monitorar (separadas por vírgula): ").strip()
    keywords = "|".join(k.strip() for k in keywords_raw.split(",") if k.strip())

    lat = input("Latitude do centro da região (ex: -23.550): ").strip()
    lng = input("Longitude do centro da região (ex: -46.633): ").strip()

    radius_input = input(f"Raio de busca em metros (Enter para {config.DEFAULT_SEARCH_RADIUS}): ").strip()
    radius = int(radius_input) if radius_input.isdigit() else config.DEFAULT_SEARCH_RADIUS

    client_id_suggestion = _slug(client_name)
    client_id_input = input(f"ID do cliente (slug) [{client_id_suggestion}]: ").strip()
    client_id = client_id_input if client_id_input else client_id_suggestion

    client_dict = {
        "client_id": client_id,
        "client_name": client_name,
        "place_id": place_id,
        "latitude": lat,
        "longitude": lng,
        "search_radius_meters": radius,
        "keywords": keywords,
        "city": city,
        "created_at": date.today().isoformat(),
    }

    data_manager.save_client(client_dict)
    print(f"\n{Fore.GREEN}✓ Cliente '{client_name}' cadastrado com ID '{client_id}'{Style.RESET_ALL}")


def cmd_list_clients(args):
    config.ensure_dirs()
    from tabulate import tabulate
    df = data_manager.load_clients()
    if df.empty:
        print("Nenhum cliente cadastrado ainda. Use: python main.py add-client")
        return
    print()
    display_cols = ["client_id", "client_name", "city", "search_radius_meters", "created_at"]
    available = [c for c in display_cols if c in df.columns]
    print(tabulate(df[available].values.tolist(), headers=available, tablefmt="rounded_outline"))


def cmd_run(args):
    config.validate_api_key()
    config.ensure_dirs()

    df_clients = data_manager.load_clients()
    if df_clients.empty:
        print("Nenhum cliente cadastrado.")
        return

    if args.all:
        clients = df_clients.to_dict("records")
    elif args.client:
        row = df_clients[df_clients["client_id"] == args.client]
        if row.empty:
            print(f"{Fore.RED}Cliente '{args.client}' não encontrado.{Style.RESET_ALL}")
            return
        clients = row.to_dict("records")
    else:
        print("Use --client [id] ou --all")
        return

    for client in clients:
        _run_client(client, keyword_filter=getattr(args, "keyword", None), verbose=getattr(args, "verbose", False))


def _run_client(client: dict, keyword_filter: str | None, verbose: bool):
    cid = client["client_id"]
    cname = client["client_name"]
    place_id = client["place_id"]
    lat = float(client["latitude"])
    lng = float(client["longitude"])
    radius = int(client.get("search_radius_meters") or config.DEFAULT_SEARCH_RADIUS)
    keywords = [k.strip() for k in str(client.get("keywords", "")).split("|") if k.strip()]

    if keyword_filter:
        keywords = [k for k in keywords if k == keyword_filter] or keywords

    print(f"\n{Fore.WHITE}{Style.BRIGHT}[GBP Analyzer] Rodando análise para: {cname}{Style.RESET_ALL}")

    report_rows = []
    all_competitors = []

    for i, keyword in enumerate(keywords, 1):
        print(f"\n{Fore.YELLOW}→ Keyword {i}/{len(keywords)}: \"{keyword}\"{Style.RESET_ALL}")
        print(f"  Buscando na região (lat: {lat:.3f}, lng: {lng:.3f}) raio: {radius}m...")

        results = places_api.search_places(
            query=keyword,
            latitude=lat,
            longitude=lng,
            radius=radius,
            api_key=config.API_KEY,
            max_results=config.MAX_RESULTS,
        )
        time.sleep(0.5)

        if not results:
            print(f"  {Fore.RED}Nenhum resultado retornado pela API.{Style.RESET_ALL}")
            continue

        print(f"  {len(results)} resultados encontrados.")

        enriched_results = [analyzer._extract_place_info(p) for p in results]
        analysis = analyzer.rank_competitors(results, place_id)

        insights = analyzer.generate_insights(
            analysis["client_data"],
            [c for c in analysis["all_results"] if c["place_id"] != place_id],
        )

        reporter.print_summary(cid, keyword, analysis, insights, verbose=verbose)

        # Persistência
        print()
        snap_path = data_manager.save_snapshot(cid, keyword, enriched_results, place_id)
        print(f"  Salvando snapshot... {Fore.GREEN}✓{Style.RESET_ALL}")

        data_manager.append_history(
            client_id=cid,
            keyword=keyword,
            position=analysis["position_client"],
            score=analysis["client_data"]["score"] if analysis["client_data"] else None,
            total_results=analysis["total_results"],
            top1_score=analysis["top1_score"],
            score_gap=analysis["score_gap"],
        )
        print(f"  Atualizando histórico... {Fore.GREEN}✓{Style.RESET_ALL}")

        all_competitors.extend(analysis["competitors"])

        report_rows.append({
            "client_id": cid,
            "keyword": keyword,
            "search_date": date.today().isoformat(),
            "position": analysis["position_client"],
            "total_results": analysis["total_results"],
            "client_score": analysis["client_data"]["score"] if analysis["client_data"] else None,
            "top1_score": analysis["top1_score"],
            "score_gap": analysis["score_gap"],
            "insights": " | ".join(insights),
        })

        time.sleep(0.5)

    if all_competitors:
        data_manager.save_competitors(cid, all_competitors)
        print(f"\n  Salvando análise de concorrentes... {Fore.GREEN}✓{Style.RESET_ALL}")

    if report_rows:
        report_path = data_manager.save_report(cid, report_rows)
        print(f"\n{Fore.WHITE}{Style.BRIGHT}[GBP Analyzer] Análise concluída. Relatório salvo em:")
        print(f"  {report_path}{Style.RESET_ALL}")


def cmd_history(args):
    config.ensure_dirs()
    if not args.client or not args.keyword:
        print("Use: python main.py history --client [id] --keyword [keyword]")
        return
    reporter.print_history_trend(args.client, args.keyword)


def cmd_compare(args):
    config.ensure_dirs()
    if not args.client:
        print("Use: python main.py compare --client [id]")
        return

    df = data_manager.load_clients()
    row = df[df["client_id"] == args.client]
    if row.empty:
        print(f"Cliente '{args.client}' não encontrado.")
        return

    client = row.iloc[0]
    keywords = [k.strip() for k in str(client.get("keywords", "")).split("|") if k.strip()]
    reporter.print_compare(args.client, keywords)


def _slug(text: str) -> str:
    import re, unicodedata
    nfkd = unicodedata.normalize("NFKD", text)
    ascii_str = nfkd.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", ascii_str.lower()).strip("_")


def main():
    parser = argparse.ArgumentParser(
        prog="gbp-analyzer",
        description="GBP Local Analyzer — Monitoramento de posicionamento no Google Maps",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("add-client", help="Cadastrar novo cliente interativamente")
    sub.add_parser("list-clients", help="Listar clientes cadastrados")

    run_p = sub.add_parser("run", help="Executar análise para um ou todos os clientes")
    run_group = run_p.add_mutually_exclusive_group(required=True)
    run_group.add_argument("--client", metavar="ID", help="ID do cliente")
    run_group.add_argument("--all", action="store_true", help="Todos os clientes")
    run_p.add_argument("--keyword", metavar="KW", help="Filtrar por keyword específica")
    run_p.add_argument("--verbose", action="store_true", help="Exibir todos os resultados")

    hist_p = sub.add_parser("history", help="Exibir histórico de posicionamento")
    hist_p.add_argument("--client", metavar="ID", required=True)
    hist_p.add_argument("--keyword", metavar="KW", required=True)

    cmp_p = sub.add_parser("compare", help="Comparativo cliente vs top 3 por keyword")
    cmp_p.add_argument("--client", metavar="ID", required=True)

    args = parser.parse_args()

    dispatch = {
        "add-client": cmd_add_client,
        "list-clients": cmd_list_clients,
        "run": cmd_run,
        "history": cmd_history,
        "compare": cmd_compare,
    }

    if args.command in dispatch:
        dispatch[args.command](args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
