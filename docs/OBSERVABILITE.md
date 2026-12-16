# Observabilite

Le backend ajoute un identifiant de correlation `X-Correlation-ID` a chaque reponse HTTP, journalise la route, le statut et la duree, et persiste les erreurs HTTP 5xx comme evenements. Les evenements d'inspection et durées de traitement sont consultables dans le detail du dossier et dans les vues BI.

`GET /metrics` expose `vistara_http_requests_total` et `vistara_http_request_duration_seconds_sum`. Les compteurs sont locaux au processus et perdus au redemarrage. Le endpoint n'inclut aucun transcript, nom d'equipement, texte de document ou ID d'inspection dans ses labels.

`ops/prometheus/prometheus.yml` et la source Grafana fournissent une configuration de depart. Aucun service Prometheus/Grafana n'est actif dans Compose; l'etat de la plateforme ne doit donc pas le presenter comme installe.
