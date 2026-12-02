# Dépannage

## Le script plante au démarrage avec une erreur sur `encoding`

```
TypeError: basicConfig() got an unexpected keyword argument 'encoding'
```

Le paramètre `encoding` de `logging.basicConfig()` n'existe qu'à partir de Python 3.9. Beaucoup de NAS Synology embarquent une version plus ancienne. Le script configure donc le journal avec un `FileHandler` explicite, compatible avec les anciennes versions.

Pour connaître votre version :

```sh
python3 --version
```

---

## « Dossier introuvable » dans le journal

```
❌ Dossier introuvable : /volume1/...
   Vérifie que Cloud Sync est bien synchronisé.
```

- Vérifiez `target_path` dans `config.ini` (majuscules et espaces comptent).
- Vérifiez que la tâche planifiée s'exécute avec un utilisateur qui a accès au dossier.
- Si le dossier vient de OneDrive : ouvrez **Cloud Sync** et regardez l'état de la connexion.

---

## Cloud Sync se déconnecte de OneDrive régulièrement

Si votre compte Microsoft 365 est soumis à une **stratégie d'accès conditionnel** qui redemande l'authentification multifacteur périodiquement (par exemple tous les mois), le jeton OAuth de Cloud Sync expire et la synchronisation s'arrête.

Le script continue de tourner, mais il ne voit plus les nouvelles photos.

**Solution :** dans Cloud Sync, modifier la connexion OneDrive et se ré-authentifier. Pensez à le faire après chaque échéance MFA.

---

## « Ignoré (dernière exécution il y a X h) »

C'est le verrou qui empêche deux exécutions rapprochées. Pour forcer une exécution :

```sh
rm /tmp/rename_auto.lock
```

(ou le chemin défini par `lock_file`).

---

## « Pillow non installé — Phase 2 ignorée »

```sh
pip3 install Pillow
```

Si `pip3` n'existe pas, installez-le d'abord :

```sh
python3 -m ensurepip --user
```

---

## La phase 2 ne se lance plus

Message : `Phase 2 ignorée : _A_TRIER existe déjà (triage en attente)`.

C'est voulu : tant que le tri précédent n'est pas terminé, aucun nouveau groupe n'est créé. Terminez le tri puis supprimez `_A_TRIER`.

---

## La phase 2 est lente

La comparaison se fait entre toutes les paires d'images. Sur un petit NAS, plusieurs milliers de photos peuvent prendre du temps. La tâche tournant la nuit, ce n'est en général pas gênant.

---

## Trop (ou pas assez) de photos détectées comme similaires

Ajustez `similarity_threshold` dans `config.ini` :

| Valeur | Effet |
|--------|-------|
| 0–5    | Quasi-identiques seulement |
| 10     | Défaut : doublons, rafales, légères retouches |
| 15–20  | Plus large : risque de faux positifs |
