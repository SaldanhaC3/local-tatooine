from tabulate import tabulate
from colorama import init, Fore, Style
import data_manager

init(autoreset=True)


def _color_pos(pos, client_pos):
    if pos == client_pos:
        return Fore.CYAN + str(pos) + Style.RESET_ALL
    if pos == 1:
        return Fore.YELLOW + str(pos) + Style.RESET_ALL
    return str(pos)


def print_summary(client_id: str, keyword: str, analysis: dict, insights: list[str], verbose: bool = False):
    pos = analysis["position_client"]
    total = analysis["total_results"]
    client = analysis["client_data"]
    top1_score = analysis["top1_score"]
    gap = analysis["score_gap"]

    print()
    if pos:
        pos_str = Fore.CYAN + f"#{pos}" + Style.RESET_ALL
        score_str = Fore.CYAN + str(client["score"]) + Style.RESET_ALL
        gap_str = (Fore.RED if gap and gap < 0 else Fore.GREEN) + str(gap) + Style.RESET_ALL
        print(f"  {Fore.WHITE}Cliente encontrado na posição {pos_str} de {total}")
        print(f"  Score do cliente: {score_str}/100 | Score do #1: {top1_score}/100 | Gap: {gap_str}")
    else:
        print(f"  {Fore.RED}Cliente NÃO encontrado nos top {total} resultados")

    all_results = analysis["all_results"]
    top5 = all_results[:5]
    table_data = []
    for i, r in enumerate(top5):
        flag = f"{Fore.CYAN}✓ sim{Style.RESET_ALL}" if r["place_id"] == (client["place_id"] if client else "") else "não"
        table_data.append([
            i + 1,
            r["business_name"][:22],
            r.get("rating") or "—",
            r.get("review_count") or 0,
            r.get("score") or 0,
            flag,
        ])

    print()
    print(f"  {Fore.WHITE}{Style.BRIGHT}TOP 5 RESULTADOS:")
    print(tabulate(
        table_data,
        headers=["Pos", "Nome", "Nota", "Reviews", "Score", "Cliente?"],
        tablefmt="rounded_outline",
    ))

    if insights:
        print()
        print(f"  {Fore.WHITE}{Style.BRIGHT}INSIGHTS:")
        for line in insights:
            color = Fore.RED if line.startswith("⚠") else Fore.GREEN
            print(f"  {color}{line}")

    if verbose and all_results:
        print()
        print(f"  {Fore.WHITE}{Style.BRIGHT}TODOS OS RESULTADOS ({len(all_results)}):")
        all_table = [
            [
                i + 1,
                r["business_name"][:28],
                r.get("rating") or "—",
                r.get("review_count") or 0,
                r.get("score") or 0,
            ]
            for i, r in enumerate(all_results)
        ]
        print(tabulate(all_table, headers=["Pos", "Nome", "Nota", "Reviews", "Score"], tablefmt="simple"))


def print_history_trend(client_id: str, keyword: str):
    df = data_manager.load_history(client_id)
    if df.empty:
        print(f"  Sem histórico para {client_id}.")
        return

    filtered = df[df["keyword"] == keyword].copy()
    if filtered.empty:
        print(f"  Sem histórico para keyword '{keyword}'.")
        return

    table = filtered[["date", "position", "score", "top1_score", "score_gap", "total_results"]].values.tolist()
    print()
    print(f"  {Fore.WHITE}{Style.BRIGHT}HISTÓRICO — {keyword}")
    print(tabulate(table, headers=["Data", "Posição", "Score", "Score #1", "Gap", "Total"], tablefmt="rounded_outline"))


def print_compare(client_id: str, keywords: list[str]):
    print()
    print(f"  {Fore.WHITE}{Style.BRIGHT}COMPARATIVO DE KEYWORDS — {client_id}")

    for keyword in keywords:
        df = data_manager.load_last_snapshot(client_id, keyword)
        if df.empty:
            print(f"\n  [Sem dados para '{keyword}']")
            continue

        client_row = df[df["is_client"] == True]
        top3 = df[df["is_client"] != True].head(3)

        print(f"\n  Keyword: {Fore.YELLOW}{keyword}{Style.RESET_ALL}")
        if not client_row.empty:
            cr = client_row.iloc[0]
            print(f"  Cliente: pos #{int(cr['position'])} | score {cr['score']} | {cr['review_count']} reviews | nota {cr['rating']}")
        else:
            print(f"  {Fore.RED}Cliente não encontrado no último snapshot")

        top3_table = [
            [int(r["position"]), r["business_name"][:24], r["rating"], int(r["review_count"]), int(r["score"])]
            for _, r in top3.iterrows()
        ]
        if top3_table:
            print(tabulate(top3_table, headers=["Pos", "Concorrente", "Nota", "Reviews", "Score"], tablefmt="simple"))
