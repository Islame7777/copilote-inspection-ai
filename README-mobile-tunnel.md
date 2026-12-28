# Connexion téléphone avec Cloudflare Quick Tunnel

Ce mode donne au téléphone une URL HTTPS publique temporaire afin que le navigateur mobile autorise la caméra. Le téléphone n’a besoin d’aucun certificat à installer. Le backend FastAPI reste lié à `127.0.0.1:8000`; `cloudflared` ne cible que Nginx, dont le listener tunnel est publié sur `127.0.0.1:8080`. Nginx n’achemine que la page mobile et son WebSocket JPEG.

Le mode LAN HTTPS existant sur le port 8443 reste disponible. Le listener 8443 conserve son certificat local et son usage LAN; le script Quick Tunnel n’envoie pas le trafic Cloudflare vers ce listener.

## Prérequis après un clone Git

1. Windows 10/11 et PowerShell 5.1 ou PowerShell 7.
2. Docker Desktop démarré avec le moteur Linux et Docker Compose v2.
3. Un fichier `.env` local créé depuis `.env.example`, avec les secrets requis renseignés.
4. Le script crée une paire auto-signée locale pour le listener LAN Nginx si elle est absente. Ces fichiers restent ignorés par Git et ne sont pas utilisés pour chiffrer le trajet entre le téléphone et Cloudflare.
5. Un accès Internet sortant vers Cloudflare. Aucune règle entrante Windows n’est requise pour Quick Tunnel.

Exemple de préparation de la configuration dans PowerShell, depuis la racine du dépôt :

```powershell
Copy-Item .env.example .env
notepad .env
```

Le script utilise Docker et l’image `alpine/openssl` pour créer `ops/mobile-certs/server.crt` et `server.key` si les deux fichiers sont absents. Ce certificat sert uniquement au mode LAN; ne l’installe pas sur le téléphone pour Quick Tunnel.

## Démarrage

Depuis la racine du dépôt :

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\start-mobile-tunnel.ps1
```

Le script vérifie Docker, démarre ou reconstruit les seuls services `backend` et `mobile_gateway` avec Compose, lance `cloudflared`, puis lit l’URL Quick Tunnel affichée par Cloudflare. Si `cloudflared.exe` n’est pas dans le `PATH`, le script le télécharge depuis la release officielle GitHub de Cloudflare et exige une signature Authenticode valide dont le signataire indique Cloudflare. Le binaire et les journaux sont rangés dans `.mobile-runtime/`, ignoré par Git.

Apres affichage de l URL temporaire, ouvre `http://127.0.0.1:8000`, va dans « Ligne d inspection », puis cree une invitation avec « Connecter mon telephone ». Scanne le QR et autorise la camera. L apercu JPEG arrive au poste a 3 images/s. Les captures manuelles restent dans IndexedDB; seules les photos cochees sont envoyees au pipeline d inspection.

Appuie sur Entrée dans la fenêtre PowerShell pour arrêter `cloudflared`. Le script recrée ensuite uniquement le conteneur backend avec la configuration précédente; il ne supprime aucun conteneur, volume ni donnée. Une interruption PowerShell déclenche aussi le nettoyage du processus tunnel.

## Pare-feu Windows et ports

- Quick Tunnel initie une connexion sortante vers Cloudflare. N’ouvre pas les ports 8000 ni 8080 dans le pare-feu Windows.
- `127.0.0.1:8080` est le listener d’origine Nginx réservé au processus local `cloudflared`.
- `127.0.0.1:8000` reste l’interface/backend local.
- Le port 8443 reste l’entrée LAN HTTPS existante. Pour le mode LAN, une règle entrante privée peut être nécessaire si le pare-feu Windows bloque cette connexion. Dans PowerShell administrateur, une règle dédiée peut être créée avec :

```powershell
New-NetFirewallRule -DisplayName 'Vistara Mobile LAN HTTPS' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8443 -Profile Private
```

Pour retirer cette règle plus tard :

```powershell
Remove-NetFirewallRule -DisplayName 'Vistara Mobile LAN HTTPS'
```

## Sécurité et dépannage

- Le tunnel Quick est temporaire et son adresse change au prochain lancement. Le QR contient l’adresse courante et un jeton aléatoire de 43 caractères, valable 15 minutes; « Révoquer l’invitation » l’invalide immédiatement.
- Nginx expose `GET /mobile/<jeton>`, `GET /mobile/<jeton>/status`, `POST /mobile/<jeton>/analyze` et `WS /ws/mobile/phone/<jeton>`. Les routes HTTP gardent les en-tetes `Host` et `Origin` pour les controles de session backend; les autres API, Swagger, analytics et l interface desktop restent bloquees. La limite est 21 Mio pour une image backend de 20 Mio avec multipart.
- Le backend vérifie l’hôte d’origine exact attendu et l’Origin public exact. Il ignore `X-Forwarded-*`; le mode LAN garde ses hôtes/origines propres. Le QR tunnel ne contient jamais une IP privée ni le port 8443.
- « Docker Desktop / daemon indisponible » : démarre Docker Desktop, attends que le moteur soit prêt, puis relance le script.
- « Certificat LAN Nginx absent » : fournis `ops/mobile-certs/server.crt` et `server.key` localement. Ne les ajoute pas à Git.
- « Signature Authenticode invalide » : le script refuse le binaire téléchargé. Installe une version officielle de `cloudflared` vérifiée, puis relance avec `-CloudflaredPath C:\chemin\cloudflared.exe`.
- « Aucune URL Quick Tunnel reçue » : consulte les deux journaux dans `.mobile-runtime`, vérifie la connexion Internet et les connexions sortantes autorisées vers Cloudflare, puis relance.
- « Invitation ou origine refusée » : rescane le QR du lancement en cours. Un ancien QR ou une session expirée/révoquée ne fonctionne plus.
- « Accès caméra refusé » : autorise la caméra pour le site HTTPS dans les réglages du navigateur mobile, puis recharge la page.
- Si la page se charge mais les images ne remontent pas, garde la fenêtre du script ouverte et vérifie que le navigateur n’a pas mis la page en veille.

Pour revenir au mode LAN sans tunnel, arrête le script avec Entrée puis crée l’invitation depuis « Ligne d’inspection » en indiquant l’IPv4 du PC sur le partage de connexion.
## Guide illustré de l’application

Les captures ci-dessous ont été prises dans l’application Vistara Industria lancée localement, avec les pages rendues par le backend du dépôt. Elles montrent l’interface disponible dans cette révision. Les panneaux de données peuvent être vides ou indiquer une source de démonstration; les données NEU-DET restent signalées comme démonstration dans l’application. Aucun jeton, QR utilisable, secret ou certificat n’est conservé dans les images. Les captures sont stockées sous `docs/screenshots/` et leurs chemins relatifs fonctionnent après un clone Git.

### Ouverture et navigation

![Page d’accueil Vistara](docs/screenshots/guide-accueil.png)

Page d’accueil servie à la racine du site. Le bouton d’accès ouvre l’application.

![Vue de supervision](docs/screenshots/guide-overview.png)

La vue de supervision résume l’activité et l’état des services disponibles.

![Navigation Copilote IA](docs/screenshots/guide-assistant.png)

Le Copilote IA permet de consulter les inspections et les sources documentaires associées.

### Inspection et ligne industrielle

![Ligne d'inspection refondue](docs/screenshots/guide-line-refonte.png)

La ligne regroupe l'apercu camera, les quatre zones de production, la selection de piece et les controles dans une vue large. Les images restent absentes du convoyeur tant qu'une capture reelle n'a pas ete faite.

Depuis **Connecter mon telephone**, creez le QR, scannez-le et autorisez la camera arriere. Le PC recoit le flux JPEG a 3 images/s. **Arreter le flux** revoque l'invitation et ferme la session; **Pause** suspend le transfert vers le poste.

Pour apprendre une piece, saisissez son nom, choisissez **Creer l'echantillon**, puis gardez entre 1 et 20 images nettes. Le compteur indique le nombre restant; le backend refuse les doublons identiques et toute 21e photo. **Lancer le test** cree une memoire PatchCore separee; avec une seule photo, le seuil est calcule par distance au plus proche voisin entre patches de cette image.

Choisissez ensuite cette memoire, demarrez l'inspection, puis utilisez **Capturer la piece** pour enregistrer l'image courante et son resultat PatchCore reel. La capture est ajoutee a une inspection et a son evenement de session en base; le verdict et l'image apparaissent sur le convoyeur. Le flux est une suite de photos JPEG; il n'enregistre pas de video.

![Surveillance en direct](docs/screenshots/guide-inspect.png)

La vue de surveillance en direct expose les commandes de caméra et l’état de la source.

![Importer une image et un audio](docs/screenshots/guide-inspect-import.png)

Cette vue secondaire de la surveillance permet de préparer une inspection à partir de fichiers.

![Connexion téléphone et QR masqué](docs/screenshots/guide-qr-masque.png)

Capture du vrai dialogue après création d’une invitation Quick Tunnel. Le QR et l’adresse porteuse du jeton ont été masqués avant l’enregistrement de la capture.

![Page mobile Caméra Vistara](docs/screenshots/guide-mobile-camera.png)

Page mobile réellement servie par `/mobile/{token}`. Pour cette capture, le chemin de page a été ouvert en local afin de ne pas faire transiter un jeton temporaire vers Internet depuis le navigateur de capture.

![État caméra indisponible dans le navigateur de capture](docs/screenshots/guide-mobile-camera-indisponible.png)

Le navigateur headless utilisé ici ne fournit aucun périphérique caméra et affiche donc « Not supported ». Ce visuel n’est pas un refus d’autorisation Android/iOS; sur un téléphone, autorisez la caméra lorsque le navigateur le demande.

### Inspections, rapports et suivi

![Historique des inspections](docs/screenshots/guide-history.png)

L’historique affiche des dossiers de démonstration déjà présents dans la base du projet et leur provenance déclarée. Les lignes marquées « demo » ou « NEU-DET » ne sont pas des inspections de production.

![Détail d’une inspection de démonstration](docs/screenshots/guide-inspection-detail-demo.png)

Le panneau de détail est ouvert sur un enregistrement de démonstration existant. Il illustre le rapport et ses informations de revue; aucune inspection réelle n’a été ajoutée pour produire cette capture.

![Rapports](docs/screenshots/guide-reports.png)

La page des rapports donne accès aux dossiers préparés pour revue.

![Gestion des équipements](docs/screenshots/guide-equipment.png)

La vue équipements regroupe les contextes d’inspection connus.

![Centre d’alertes](docs/screenshots/guide-alerts.png)

Les alertes persistantes et les actions de revue sont accessibles depuis ce panneau.

### Analytique, connaissances et exploitation

![Analytics](docs/screenshots/guide-analytics.png)

Les statistiques descriptives portent sur les inspections enregistrées et les filtres visibles.

![Documents et connaissances RAG](docs/screenshots/guide-documents.png)

La bibliothèque de documents expose les sources utilisées par la consultation RAG.

![IA et MLOps](docs/screenshots/guide-models.png)

La page présente l’état des modèles et les informations MLOps effectivement configurées.

![Corrections humaines](docs/screenshots/guide-corrections.png)

Les corrections opérateur et leur historique sont présentés dans cette vue.

![Performance et observabilité](docs/screenshots/guide-observability.png)

Les indicateurs d’observabilité reflètent les services joignables au moment de la capture.

![Orchestration](docs/screenshots/guide-orchestration.png)

Cette page expose les fonctions d’orchestration présentes dans l’interface.

![Power BI](docs/screenshots/guide-bi.png)

La page Power BI affiche l’intégration configurée dans ce dépôt.

![Paramètres](docs/screenshots/guide-settings.png)

Les réglages et informations de configuration de l’application sont accessibles ici.

### Parcours complet téléphone

1. Clone le dépôt, configure `.env` à partir de `.env.example`, démarre Docker Desktop, puis lance `Set-ExecutionPolicy -Scope Process Bypass` et `.\scripts\start-mobile-tunnel.ps1` dans PowerShell.
2. Attends le message `Tunnel actif : https://…trycloudflare.com`. Laisse cette fenêtre PowerShell ouverte; elle maintient le tunnel et nettoie le processus à l’arrêt.
3. Sur le PC, ouvre `http://127.0.0.1:8000`, puis choisis **Ligne d’inspection** dans le menu.
4. Choisis **Connecter mon téléphone**, puis **Créer le QR code**. L’invitation est valable 15 minutes; l’adresse publique est celle du tunnel courant.
5. Scanne le QR avec l’appareil photo du téléphone et ouvre le lien dans le navigateur. Autorise l’accès à la caméra arrière.
6. La page mobile établit `wss://` vers le domaine du QR et envoie jusqu’à trois images JPEG par seconde. Le PC affiche les images, verdicts et scores dans la ligne.
7. Pour finir, arrête la caméra depuis le téléphone puis appuie sur Entrée dans la fenêtre PowerShell du tunnel. Le backend est restauré avec sa configuration LAN précédente.

N’ouvre pas les ports 8000 et 8080 dans le pare-feu Windows pour Quick Tunnel. Une règle entrante 8443 n’est pertinente que pour le mode LAN décrit plus haut. Le QR d’illustration est volontairement inutilisable; génère toujours une nouvelle invitation dans l’application.

### Dépannage illustré

| Symptôme | À vérifier |
| --- | --- |
| Docker ou backend indisponible | Lance Docker Desktop, attends l’état prêt, puis relance le script. Vérifie `docker compose --profile mobile ps`. |
| Aucun lien `trycloudflare.com` | Garde PowerShell ouverte et consulte les journaux dans `.mobile-runtime`. Vérifie l’accès Internet sortant puis relance le script. |
| QR expiré ou refusé | Les invitations expirent après 15 minutes et sont révoquées à l’arrêt/redémarrage du backend. Génère un QR neuf. |
| La page mobile s’ouvre mais la caméra ne démarre pas | Vérifie l’autorisation caméra du navigateur et ses réglages de site, puis recharge. Le navigateur de capture headless de ce guide n’avait pas de caméra physique; son état « Not supported » n’est pas une capture de téléphone. |
| Le PC ne reçoit pas d’images | Laisse la page au premier plan, vérifie le réseau du téléphone et le maintien du tunnel, puis recrée une session. |
| Avertissement certificat sur le téléphone | Vérifie que le QR commence par `https://…trycloudflare.com`. Le certificat LAN du PC ne doit pas être installé pour le Quick Tunnel. |

## Portée des captures et vérifications

Les seize entrées du menu et la page d’accueil ont été capturées avec l’application en fonctionnement. La page mobile réelle et le dialogue QR ont également été rendus; le QR et son jeton ont été masqués. Le navigateur de capture n’avait pas d’accès réseau sortant vers Cloudflare ni de caméra matérielle. Une transmission caméra depuis un vrai téléphone et une capture d’un rapport de détail alimenté par une nouvelle inspection n’ont donc pas été réalisées ici. Les contrôles automatiques de sécurité du mode tunnel sont couverts séparément par `tests/test_mobile_tunnel.py` et `tests/test_security.py`.
