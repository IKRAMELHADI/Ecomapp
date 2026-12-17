# Observabilité AquaSave

## Ce qui tourne

Prometheus, Grafana, le collecteur OpenTelemetry et Jaeger démarrent avec le reste de la plateforme (`docker compose up -d`). Grafana est en accès anonyme en lecture pour la démonstration ; Prometheus garde ses métriques sept jours, Jaeger ses traces en mémoire.

| Interface | Adresse |
| --- | --- |
| Prometheus, cibles | http://127.0.0.1:9090/targets |
| Prometheus, alertes | http://127.0.0.1:9090/alerts |
| Grafana, plateforme | http://127.0.0.1:3000/d/aquasave-platform |
| Grafana, pipeline data | tableau « AquaSave · Pipeline data et indicateurs par rôle » |
| Jaeger | http://127.0.0.1:16686/ |
| Onglet Platform Observability | http://127.0.0.1:5190/#observability (compte `admin`) |

Cibles collectées toutes les 3 s (`observability/prometheus/prometheus.yml`) : gateway Kong (port d'état 8100), Auth, Catalogue, Commandes, Stock, Paiement, API Dashboard, collecteur de clics, jobs Spark et exporteur du lake. Les règles d'alerte sont évaluées chaque seconde : `observability/prometheus/alerts.yml` pour la disponibilité des services, `data/prometheus/alerts.yml` pour le pipeline data.

## États et alertes

| État | Condition |
| --- | --- |
| OK | Le scrape réussit et le service se déclare prêt |
| Dégradé | Le scrape réussit mais le contrôle de dépendance échoue, par exemple le ping MongoDB |
| Indisponible | Prometheus ne parvient pas à collecter le service |
| Inconnu | Il manque un échantillon de disponibilité ou de readiness |

L'alerte `AquaSaveServiceUnavailable` part dès la première collecte en échec, sans délai de grâce, puis se résout au retour du service. L'onglet Platform Observability lit ces états par l'API Dashboard (`GET /v1/dashboard/services`, réservé à `admin`), qui interroge Prometheus ; si Prometheus ne répond pas, la route renvoie 503.

## Traces

Kong ouvre la trace (`aquasave-gateway`) et transmet le contexte W3C ; Catalogue, Commandes et Paiement exportent leurs spans au collecteur OpenTelemetry (Auth, Stock et la partie data n'exportent que des métriques). Les spans ne stockent ni corps GraphQL, ni variables, ni jetons.

## Panne contrôlée

```bash
docker compose stop payments    # Paiement passe « Indisponible » avec son alerte en moins de 10 s
docker compose start payments   # retour à l'état OK
```

L'état se suit dans l'onglet, dans Grafana et dans Prometheus. Les règles se testent sans plateforme : `bash ci/config.sh` lance `promtool check config` et `promtool test rules` sur `observability/prometheus/alerts.test.yml`.

## Preuves de la recette

Le [relevé JSON](../observability/evidence.json) et les captures [Catalog indisponible](../observability/evidence/catalog-indisponible.png) et [Catalog rétabli](../observability/evidence/catalog-retabli.png) datent de la première version, avant le compose unique et Kong. Le script qui les produisait (`observability/demo.py`) lançait l'ancienne gateway Python et n'est plus utilisable en l'état ; la panne contrôlée ci-dessus le remplace.
