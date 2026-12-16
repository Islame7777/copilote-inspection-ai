# Notices de composants web

Les distributions locales sont embarquées pour que le tableau de bord fonctionne hors ligne. Leurs avis de licence sont conservés à côté des fichiers servis sous `backend/app/static/`.

| Composant | Version | Licence / avis |
|---|---:|---|
| Apache ECharts | 5.6.0 | Apache License 2.0; texte dans `backend/app/static/echarts.LICENSE.txt`. |
| GSAP | 3.13.0 | Standard « No Charge » license; [conditions officielles](https://gsap.com/standard-license). Le produit ne facture pas l'accès à GSAP et n'est pas un éditeur visuel no-code concurrent de Webflow. |

Les versions sont épinglées dans `package.json` et le graphe de dépendances dans `package-lock.json`. `npm audit` n'a pas pu joindre l'endpoint de sécurité npm depuis cet environnement; l'installation npm a signalé une vulnérabilité modérée sans détail accessible. Il faut relancer l'audit avec un accès au registre avant une diffusion commerciale.
