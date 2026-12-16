# Démonstration reproductible

## Démarrage PowerShell

À la racine du dépôt :

```powershell
docker compose up -d --build
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/health
```

La première construction installe les dépendances déjà déclarées, y compris Alembic ; aucun modèle IA n'est téléchargé par cette commande. Elle peut nécessiter un accès réseau pour les paquets Python. Les poids locaux sont conservés sous `data/` et `patchcore/models/`.

Ouvrir `http://127.0.0.1:8000/`. Autoriser la caméra dans le navigateur, lancer Live Inspection, comparer le FPS d'inférence et la latence affichés, puis capturer une frame pour créer une inspection persistée. Le fallback caméra est l'import image classique depuis le formulaire.

Consulter les inspections et leur chronologie dans l'interface, ainsi que les endpoints `GET /analytics/overview`, `GET /system/status`, `GET /alerts` et `GET /analytics/export.csv`. La base documentaire peut rester vide : l'interface et l'assistant signalent l'absence de sources. Pour tester la génération, Ollama et un modèle local doivent être installés séparément sur la machine ; le projet ne les télécharge pas.

Pour valider/rejeter un rapport, utiliser son formulaire de revue et renseigner le nom du technicien. L'interface de détection live est YOLO11 ; PatchCore est utilisé sur l'inspection capturée selon le type de pièce sélectionné dans le formulaire classique.

## Tests

```powershell
docker compose run --rm --no-deps -e PYTHONPATH=/code backend pytest -q
```

La caméra réelle doit être testée dans le navigateur de la machine de démonstration ; un test automatisé de websocket ne valide ni la permission matérielle, ni le FPS d'une caméra donnée.
