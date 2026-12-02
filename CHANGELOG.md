# Changelog

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/).

## [1.0.0] - 2026-12-02

### Ajouté
- Phase 1 : renommage automatique `NomDossier_N.ext`, récursif, sans collision.
- Phase 2 : détection des photos similaires par hash perceptuel (Pillow), groupes copiés dans `_A_TRIER/` avec `_MAPPING.csv`.
- Fichier de configuration `config.ini` (modèle : `config.example.ini`).
- Verrou anti-double exécution et journal auto-tronqué.

### Corrigé
- Compatibilité Python < 3.9 : remplacement de `logging.basicConfig(encoding=...)` par un `FileHandler` explicite.
