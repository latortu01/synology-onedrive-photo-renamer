#!/usr/bin/env python3
# ============================================================
# SCRIPT - RENOMMAGE + DÉTECTION DE PHOTOS SIMILAIRES
# NAS Synology (DSM) / exécution automatique par tâche planifiée
# ============================================================
# Phase 1 : Renomme les nouveaux fichiers au format NomDossier_N.ext
# Phase 2 : Détecte les photos visuellement similaires (hash perceptuel)
#           et les copie dans _A_TRIER/Groupe_XXX/ pour un tri manuel
#
# Configuration : config.ini (à côté du script) ou chemin passé
#                 en premier argument :
#                     python3 rename_auto_nas.py /chemin/vers/config.ini
# Compatibilité : Python 3.6+ (pas de fonctionnalités 3.9+)
# ============================================================

import os
import re
import sys
import time
import shutil
import logging
import csv
import configparser
from pathlib import Path

# ============================================================
# ⚙️  CONFIGURATION
# ============================================================

SCRIPT_DIR          = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG_FILE = os.path.join(SCRIPT_DIR, "config.ini")

SUPPORTED_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp",
    ".tif", ".tiff", ".ico"
}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".wmv"}
ALL_EXTENSIONS   = SUPPORTED_EXTENSIONS | VIDEO_EXTENSIONS

# Valeurs remplies par load_config()
TARGET_PATH          = None
TRIAGE_FOLDER        = "_A_TRIER"
TRASH_FOLDER         = "_CORBEILLE"
LOG_FILE             = None
LOCK_FILE            = "/tmp/rename_auto.lock"
EXCLUDED_DIRS        = set()
MIN_HOURS_BETWEEN    = 20
MAX_LOG_LINES        = 500
SIMILARITY_THRESHOLD = 10


def load_config(config_path):
    """Charge config.ini. Quitte avec un message clair si absent/incomplet."""
    global TARGET_PATH, TRIAGE_FOLDER, TRASH_FOLDER, LOG_FILE, LOCK_FILE
    global EXCLUDED_DIRS, MIN_HOURS_BETWEEN, MAX_LOG_LINES, SIMILARITY_THRESHOLD

    if not os.path.isfile(config_path):
        sys.stderr.write(
            "Fichier de configuration introuvable : %s\n"
            "Copie config.example.ini en config.ini et adapte-le.\n" % config_path
        )
        sys.exit(1)

    cfg = configparser.ConfigParser()
    with open(config_path, "r", encoding="utf-8") as f:
        cfg.read_file(f)

    try:
        TARGET_PATH = cfg.get("paths", "target_path")
        LOG_FILE    = cfg.get("paths", "log_file")
    except (configparser.NoSectionError, configparser.NoOptionError) as e:
        sys.stderr.write("Configuration incomplète : %s\n" % e)
        sys.exit(1)

    LOCK_FILE     = cfg.get("paths", "lock_file", fallback=LOCK_FILE)
    TRIAGE_FOLDER = cfg.get("folders", "triage_folder", fallback=TRIAGE_FOLDER)
    TRASH_FOLDER  = cfg.get("folders", "trash_folder", fallback=TRASH_FOLDER)

    extra = cfg.get("folders", "excluded_dirs", fallback="")
    extra_dirs = {d.strip() for d in extra.split(",") if d.strip()}
    # Dossiers à ignorer complètement
    EXCLUDED_DIRS = {TRIAGE_FOLDER, TRASH_FOLDER} | extra_dirs

    MIN_HOURS_BETWEEN    = cfg.getfloat("options", "min_hours_between", fallback=MIN_HOURS_BETWEEN)
    MAX_LOG_LINES        = cfg.getint("options", "max_log_lines", fallback=MAX_LOG_LINES)
    SIMILARITY_THRESHOLD = cfg.getint("options", "similarity_threshold", fallback=SIMILARITY_THRESHOLD)

# ============================================================
# LOGGING
# ============================================================

def setup_logging():
    """Compatible Python < 3.9 (pas de param encoding dans basicConfig)."""
    fmt    = logging.Formatter("[%(asctime)s] %(message)s",
                               datefmt="%Y-%m-%d %H:%M:%S")
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    logger.handlers = []

    # Fichier journal (encodage UTF-8 explicite)
    try:
        fh = logging.FileHandler(LOG_FILE, encoding="utf-8")
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    except Exception as e:
        print("Impossible d'ecrire le journal : %s" % e)

    # Sortie console (visible dans le resultat DSM si journalisation activee)
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt)
    logger.addHandler(ch)

def trim_log():
    if not os.path.exists(LOG_FILE):
        return
    with open(LOG_FILE, "r", encoding="utf-8") as f:
        lines = f.readlines()
    if len(lines) > MAX_LOG_LINES:
        with open(LOG_FILE, "w", encoding="utf-8") as f:
            f.writelines(lines[-MAX_LOG_LINES:])

# ============================================================
# VERROU
# ============================================================

def check_lock():
    if not os.path.exists(LOCK_FILE):
        return True
    with open(LOCK_FILE, "r") as f:
        try:
            elapsed = (time.time() - float(f.read().strip())) / 3600
            if elapsed < MIN_HOURS_BETWEEN:
                logging.info(f"⏭️  Ignoré (dernière exécution il y a {elapsed:.1f}h)")
                return False
        except (ValueError, OSError):
            pass
    return True

def write_lock():
    with open(LOCK_FILE, "w") as f:
        f.write(str(time.time()))

def clear_lock():
    """À appeler en cas d'erreur pour permettre une relance rapide."""
    if os.path.exists(LOCK_FILE):
        os.remove(LOCK_FILE)

# ============================================================
# PHASE 1 — RENOMMAGE
# ============================================================

def is_already_renamed(filename, folder_name):
    stem = Path(filename).stem
    return bool(re.match(r"^" + re.escape(folder_name) + r"_(\d+)$", stem, re.IGNORECASE))

def get_sorted_files(folder_path, extensions):
    files = []
    try:
        for entry in os.scandir(folder_path):
            if entry.is_file() and Path(entry.name).suffix.lower() in extensions:
                files.append(entry)
    except PermissionError:
        logging.warning(f"  ⚠️  Accès refusé : {folder_path}")
    files.sort(key=lambda e: e.stat().st_ctime)
    return files

def rename_folder(folder_path, stats):
    folder_name = os.path.basename(folder_path)
    files       = get_sorted_files(folder_path, ALL_EXTENSIONS)
    if not files:
        return

    already   = [f for f in files if is_already_renamed(f.name, folder_name)]
    to_rename = [f for f in files if not is_already_renamed(f.name, folder_name)]
    stats["skipped"] += len(already)

    if not to_rename:
        return

    max_idx = 0
    for f in already:
        m = re.search(r"_(\d+)$", Path(f.name).stem)
        if m:
            max_idx = max(max_idx, int(m.group(1)))

    idx = max_idx
    local_renamed = 0
    for entry in to_rename:
        idx += 1
        ext      = Path(entry.name).suffix.lower()
        new_name = f"{folder_name}_{idx}{ext}"
        new_path = os.path.join(folder_path, new_name)
        while os.path.exists(new_path):
            idx += 1
            new_name = f"{folder_name}_{idx}{ext}"
            new_path = os.path.join(folder_path, new_name)
        try:
            os.rename(entry.path, new_path)
            local_renamed += 1
            stats["renamed"] += 1
        except OSError as e:
            logging.error(f"  ❌ {entry.name} → {new_name} : {e}")
            stats["errors"] += 1

    if local_renamed > 0:
        logging.info(f"  📁 {folder_name} : {len(already)} déjà OK | {local_renamed} renommés")

def rename_recursive(base_path, stats):
    try:
        entries = list(os.scandir(base_path))
    except PermissionError:
        logging.warning(f"⚠️  Accès refusé : {base_path}")
        return
    rename_folder(base_path, stats)
    for entry in entries:
        if entry.is_dir() and entry.name not in EXCLUDED_DIRS:
            rename_recursive(entry.path, stats)

# ============================================================
# PHASE 2 — DÉTECTION DES SIMILAIRES
# ============================================================

def get_perceptual_hash(image_path):
    try:
        from PIL import Image
        with Image.open(image_path) as img:
            img    = img.convert("L").resize((16, 16), Image.LANCZOS)
            pixels = list(img.getdata())
            avg    = sum(pixels) / len(pixels)
            return [1 if p > avg else 0 for p in pixels]
    except Exception:
        return None

def hamming_distance(h1, h2):
    if h1 is None or h2 is None:
        return 256
    return sum(b1 != b2 for b1, b2 in zip(h1, h2))

def collect_images(base_path):
    images = []
    for root, dirs, files in os.walk(base_path):
        dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS]
        for f in files:
            if Path(f).suffix.lower() in SUPPORTED_EXTENSIONS:
                images.append(os.path.join(root, f))
    images.sort()
    return images

def detect_similar(base_path):
    triage_path = os.path.join(base_path, TRIAGE_FOLDER)

    if os.path.exists(triage_path):
        logging.info(f"⏭️  Phase 2 ignorée : {TRIAGE_FOLDER} existe déjà (triage en attente)")
        return

    logging.info("🔍 Phase 2 — Détection des photos similaires...")
    images = collect_images(base_path)

    if len(images) < 2:
        logging.info("   Moins de 2 images → rien à comparer.")
        return

    logging.info(f"   {len(images)} images analysées...")

    hashes = {path: get_perceptual_hash(path) for path in images}

    groups   = {}
    assigned = {}

    for path in images:
        if path in assigned:
            continue
        groups[path] = [path]
        assigned[path] = path
        for other in images:
            if other == path or other in assigned:
                continue
            if hamming_distance(hashes[path], hashes[other]) <= SIMILARITY_THRESHOLD:
                groups[path].append(other)
                assigned[other] = path

    similar_groups = {k: v for k, v in groups.items() if len(v) > 1}

    if not similar_groups:
        logging.info("   ✅ Aucun groupe similaire détecté.")
        return

    logging.info(f"   {len(similar_groups)} groupe(s) → création de {TRIAGE_FOLDER}...")
    os.makedirs(triage_path, exist_ok=True)

    mapping_file = os.path.join(triage_path, "_MAPPING.csv")
    with open(mapping_file, "w", newline="", encoding="utf-8") as csvf:
        writer = csv.writer(csvf)
        writer.writerow(["GroupeID", "FichierOriginal", "FichierTriage"])

        for g_idx, (_, members) in enumerate(similar_groups.items(), start=1):
            group_folder = os.path.join(triage_path, f"Groupe_{g_idx:03d}")
            os.makedirs(group_folder, exist_ok=True)
            logging.info(f"  📁 Groupe {g_idx} ({len(members)} photos)")

            for src_path in members:
                fname     = os.path.basename(src_path)
                dest_path = os.path.join(group_folder, fname)
                c = 1
                while os.path.exists(dest_path):
                    stem      = Path(fname).stem
                    ext       = Path(fname).suffix
                    dest_path = os.path.join(group_folder, f"{stem}_{c}{ext}")
                    c += 1
                shutil.copy2(src_path, dest_path)
                writer.writerow([g_idx, src_path, dest_path])
                logging.info(f"    ↳ {fname}")

    logging.info(f"   ✅ {TRIAGE_FOLDER} créé. Fais ton tri puis lance le nettoyage.")

# ============================================================
# MAIN
# ============================================================

def main():
    config_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CONFIG_FILE
    load_config(config_path)

    setup_logging()
    logging.info("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
    logging.info("▶️  Démarrage du pipeline nuit")
    logging.info(f"   Python  : {sys.version.split()[0]}")
    logging.info(f"   Dossier : {TARGET_PATH}")

    if not check_lock():
        return

    if not os.path.isdir(TARGET_PATH):
        logging.error(f"❌ Dossier introuvable : {TARGET_PATH}")
        logging.error("   Vérifie que Cloud Sync est bien synchronisé.")
        return

    write_lock()

    # Phase 1 — Renommage
    logging.info("── Phase 1 : Renommage ──────────────────")
    stats = {"renamed": 0, "skipped": 0, "errors": 0}
    try:
        rename_recursive(TARGET_PATH, stats)
        logging.info(
            f"   Renommés : {stats['renamed']} | "
            f"Déjà OK : {stats['skipped']} | "
            f"Erreurs : {stats['errors']}"
        )
    except Exception as e:
        logging.error(f"❌ Erreur Phase 1 : {e}")
        clear_lock()

    # Phase 2 — Détection similaires
    logging.info("── Phase 2 : Détection similaires ──────")
    try:
        detect_similar(TARGET_PATH)
    except ImportError:
        logging.warning("⚠️  Pillow non installé — Phase 2 ignorée.")
        logging.warning("   Installe-le via SSH : pip3 install Pillow")
    except Exception as e:
        logging.error(f"❌ Erreur Phase 2 : {e}")

    logging.info("✅ Pipeline terminé")
    trim_log()

if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        import traceback
        traceback.print_exc()
        try:
            logging.error("CRASH :\n" + traceback.format_exc())
        except Exception:
            pass
        sys.exit(1)
