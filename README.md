# Synology OneDrive Photo Renamer

Script Python qui tourne **automatiquement sur un NAS Synology** pour garder une bibliothèque photo/vidéo propre, sans PC allumé :

1. **Renommage** des nouveaux fichiers selon le nom du dossier qui les contient : `Vacances_1.jpg`, `Vacances_2.jpg`, …
2. **Détection des photos visuellement similaires** (doublons, rafales, retouches) grâce à un hash perceptuel, regroupées dans un dossier de tri.

Pensé pour un NAS qui sert de **sauvegarde de OneDrive** via Synology **Cloud Sync**, mais fonctionne sur n'importe quel dossier.

---

## Sommaire

- [Fonctionnement](#fonctionnement)
- [Prérequis](#prérequis)
- [Installation](#installation)
- [Configuration](#configuration)
- [Tâche planifiée DSM](#tâche-planifiée-dsm)
- [Tri des photos similaires](#tri-des-photos-similaires)
- [Dépannage](docs/depannage.md)
- [Licence](#licence)

---

## Fonctionnement

```
OneDrive  ──Cloud Sync──►  NAS Synology  ──tâche planifiée (nuit)──►  rename_auto_nas.py
                                                                         │
                                       ┌─────────────────────────────────┴───────────────┐
                                       ▼                                                 ▼
                             Phase 1 : renommage                       Phase 2 : détection similaires
                       Dossier/xxx.jpg → Dossier_N.jpg              → _A_TRIER/Groupe_001/ …
                                                                    → _A_TRIER/_MAPPING.csv
```

### Phase 1 — Renommage

- Parcourt récursivement le dossier cible.
- Chaque fichier est renommé `<NomDuDossier>_<N>.<ext>` (extension en minuscules).
- Les fichiers **déjà au bon format sont ignorés** ; la numérotation reprend après le plus grand numéro existant.
- Les nouveaux fichiers sont numérotés par **date de création** (les plus anciens d'abord).
- Aucune collision possible : si un nom existe déjà, le numéro suivant est utilisé.

Formats pris en charge :

| Type   | Extensions |
|--------|------------|
| Images | `.jpg` `.jpeg` `.png` `.gif` `.bmp` `.tif` `.tiff` `.ico` |
| Vidéos | `.mp4` `.mov` `.avi` `.mkv` `.wmv` (renommage uniquement) |

### Phase 2 — Détection des similaires

- Chaque image est réduite en 16×16 niveaux de gris → empreinte de 256 bits (*average hash*).
- Deux images sont « similaires » si leur **distance de Hamming** ≤ `similarity_threshold` (10 par défaut).
- Les groupes sont **copiés** (les originaux ne bougent pas) dans `_A_TRIER/Groupe_XXX/`, avec un fichier `_MAPPING.csv` qui relie chaque copie à son original.
- Tant que `_A_TRIER` existe, la phase 2 est sautée : on ne recrée pas de groupes avant que le tri précédent soit terminé.

### Sécurités

- **Verrou** : le script ne se relance pas s'il a tourné il y a moins de `min_hours_between` heures (20 h par défaut).
- **Dossiers exclus** : `_A_TRIER`, `_CORBEILLE` et ceux listés dans la config ne sont jamais touchés.
- **Journal** tronqué automatiquement pour ne pas grossir indéfiniment.
- Si Pillow n'est pas installé, la phase 1 s'exécute quand même.

---

## Prérequis

- NAS Synology sous DSM avec accès SSH (testé sur un **DS216**).
- **Python 3.6 ou plus** (le code évite volontairement les fonctionnalités 3.9+, les vieux NAS n'en disposant pas).
- **Pillow** pour la phase 2 :
  ```sh
  pip3 install Pillow
  ```
- Optionnel : **Cloud Sync** configuré pour synchroniser OneDrive vers le NAS.

> Pas d'ImageMagick ni d'autre dépendance externe : seulement Pillow.

---

## Installation

En SSH sur le NAS :

```sh
# 1. Récupérer le script
mkdir -p ~/scripts/photo-renamer && cd ~/scripts/photo-renamer
wget https://raw.githubusercontent.com/latortu01/synology-onedrive-photo-renamer/main/rename_auto_nas.py
wget https://raw.githubusercontent.com/latortu01/synology-onedrive-photo-renamer/main/config.example.ini

# 2. Créer sa configuration
cp config.example.ini config.ini
vi config.ini

# 3. Premier test manuel
python3 rename_auto_nas.py
```

> ⚠️ **Faites un premier essai sur une copie** de vos photos : le renommage est définitif.

---

## Configuration

Toute la configuration est dans `config.ini` (jamais versionné). Voir [`config.example.ini`](config.example.ini).

| Section     | Clé                    | Défaut                   | Rôle |
|-------------|------------------------|--------------------------|------|
| `paths`     | `target_path`          | *(obligatoire)*          | Dossier racine à traiter |
| `paths`     | `log_file`             | *(obligatoire)*          | Fichier journal |
| `paths`     | `lock_file`            | `/tmp/rename_auto.lock`  | Fichier verrou |
| `folders`   | `triage_folder`        | `_A_TRIER`               | Dossier de tri des similaires |
| `folders`   | `trash_folder`         | `_CORBEILLE`             | Dossier corbeille |
| `folders`   | `excluded_dirs`        | *(vide)*                 | Autres dossiers ignorés, séparés par des virgules |
| `options`   | `min_hours_between`    | `20`                     | Délai minimum entre deux exécutions |
| `options`   | `max_log_lines`        | `500`                    | Lignes conservées dans le journal |
| `options`   | `similarity_threshold` | `10`                     | Seuil de similarité (0 = identiques, 256 = tout) |

Le script cherche `config.ini` à côté de lui. Pour un autre emplacement :

```sh
python3 rename_auto_nas.py /chemin/vers/config.ini
```

---

## Tâche planifiée DSM

**Panneau de configuration → Planificateur de tâches → Créer → Tâche planifiée → Script défini par l'utilisateur**

| Onglet      | Réglage |
|-------------|---------|
| Général     | Nom : `Renommage Photos` — Utilisateur : celui qui a les droits sur le dossier |
| Programmer  | Tous les jours, 02:00 |
| Paramètres  | Script : `python3 /var/services/homes/<utilisateur>/scripts/photo-renamer/rename_auto_nas.py` |

Cochez *Envoyer les détails d'exécution par e-mail* si vous voulez recevoir la sortie du script.

---

## Tri des photos similaires

1. Ouvrez `_A_TRIER/` (depuis OneDrive, File Station ou le partage réseau).
2. Dans chaque `Groupe_XXX/`, **supprimez les copies des photos que vous ne voulez pas garder**.
3. Le fichier `_MAPPING.csv` indique l'original correspondant à chaque copie.
4. Une fois le tri terminé, supprimez le dossier `_A_TRIER` : la détection reprendra à la prochaine exécution.

> L'automatisation de l'étape de nettoyage (déplacer vers `_CORBEILLE` les originaux rejetés) est en cours de développement.

---

## Structure du dépôt

```
.
├── rename_auto_nas.py     # le script
├── config.example.ini     # modèle de configuration
├── docs/
│   └── depannage.md       # problèmes connus et solutions
├── CHANGELOG.md
└── LICENSE
```

---

## Licence

[MIT](LICENSE) — libre d'utilisation, de modification et de redistribution.
