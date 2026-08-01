import json
import os
from dotenv import load_dotenv

load_dotenv()

DEFAULT_SEARCH_RADIUS = int(os.getenv("DEFAULT_SEARCH_RADIUS", "1500"))
MAX_RESULTS = int(os.getenv("MAX_RESULTS", "20"))

DATA_DIR = "data"
CLIENTS_DIR = os.path.join(DATA_DIR, "clients")
SNAPSHOTS_DIR = os.path.join(DATA_DIR, "snapshots")
HISTORY_DIR = os.path.join(DATA_DIR, "history")
COMPETITORS_DIR = os.path.join(DATA_DIR, "competitors")
REPORTS_DIR = os.path.join(DATA_DIR, "reports")
PROFILE_DIR = os.path.join(DATA_DIR, "profile")
GRID_DIR = os.path.join(DATA_DIR, "grid")
CHECKLIST_DIR = os.path.join(DATA_DIR, "checklist")
ERROR_LOG = os.path.join(DATA_DIR, "error_log.txt")

# Onde a chave inserida pela interface fica salva (fora do controle de versão).
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")


def ensure_dirs():
    for d in [CLIENTS_DIR, SNAPSHOTS_DIR, HISTORY_DIR, COMPETITORS_DIR, REPORTS_DIR,
              PROFILE_DIR, GRID_DIR, CHECKLIST_DIR]:
        os.makedirs(d, exist_ok=True)


def _load_settings() -> dict:
    if not os.path.exists(SETTINGS_FILE):
        return {}
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def _saved_api_key() -> str:
    return (_load_settings().get("serpapi_key") or "").strip()


# Prioridade: variável de ambiente (.env — uso avançado/CI) > chave salva pela
# interface na primeira execução (data/settings.json) > vazio.
API_KEY = os.getenv("SERPAPI_KEY", "").strip() or _saved_api_key()


def has_api_key() -> bool:
    return bool(API_KEY)


def save_api_key(key: str):
    """Salva a chave localmente (data/settings.json) e atualiza em memória.

    A partir daqui todo o app (CLI e interface web) passa a usar essa chave
    via `config.API_KEY`, sem precisar editar nenhum arquivo manualmente.
    """
    global API_KEY
    key = (key or "").strip()
    os.makedirs(DATA_DIR, exist_ok=True)
    settings = _load_settings()
    settings["serpapi_key"] = key
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)
    API_KEY = key


def clear_api_key():
    save_api_key("")


def validate_api_key():
    """Usada pela CLI (main.py). Sem chave configurada, oferece cadastro na hora."""
    if API_KEY:
        return
    print("\n[Local Tatooine] Nenhuma chave da SerpApi configurada ainda.")
    print("Crie uma gratuitamente em https://serpapi.com/manage-api-key\n")
    try:
        key = input("Cole sua chave da SerpApi (ou Enter para cancelar): ").strip()
    except (EOFError, KeyboardInterrupt):
        key = ""
    if not key:
        print("[ERRO] Chave não informada. Encerrando.")
        raise SystemExit(1)
    save_api_key(key)
    print("[OK] Chave salva em data/settings.json — não será pedida novamente.\n")
