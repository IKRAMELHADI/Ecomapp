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

## Preuve rejouable

```bash
python observability/demo.py --hold-seconds 30 --evidence observability/evidence.json
```

Sur la plateforme lancée par le compose, le script :

1. vérifie le tableau Grafana et les cibles Prometheus ;
2. envoie une requête GraphQL à travers Kong avec son propre identifiant de trace, puis retrouve dans Jaeger les spans de Kong et du Catalogue reliés ;
3. provoque une erreur GraphQL et la retrouve dans le compteur `aquasave_graphql_operations_total` ;
4. arrête le conteneur du Catalogue, attend l'état « Indisponible » dans l'API Dashboard, l'alerte `AquaSaveServiceUnavailable`, l'état 0 dans Grafana et la réponse 503 de Kong ;
5. relance le Catalogue et attend le retour à l'état OK partout.

`--hold-seconds` laisse le temps de montrer l'onglet Platform Observability pendant la panne et après le retour. Le mot de passe du compte admin est lu dans `.env`.

Relevé du 17/12 ([evidence.json](../observability/evidence.json)), trois passages identiques : alerte déclenchée 5,7 s après l'arrêt, Kong en 503 pendant la panne, Grafana à 2, puis 0, puis 2, environ 30 s pour le script complet. Les captures [Catalog indisponible](../observability/evidence/catalog-indisponible.png) et [Catalog rétabli](../observability/evidence/catalog-retabli.png) datent de la première version, avant Kong.

Réglages de Kong qui rendent la panne visible vite (`docker-compose.yml` et `gateway/kong.yml`) : DNS relu toutes les 5 s, en adresses A seulement, sans resservir d'adresse périmée ; délai de connexion de 2 s sans nouvelle tentative. Sans eux, Kong gardait l'ancienne adresse d'un conteneur recréé et faisait attendre jusqu'à 60 s avant de répondre.
