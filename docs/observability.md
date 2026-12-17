# Observabilité AquaSave

## Démarrer

La stack d’observabilité utilise un projet Compose dédié, `aquasave-observability`.
Elle ajoute quatre conteneurs et deux volumes propres à AquaSave. Les ports de la
stack sont publiés sur l’interface locale. Grafana est en accès anonyme Viewer pour
la démonstration locale. Les métriques Prometheus sont conservées sept jours et
Jaeger conserve ses traces en mémoire.

Depuis la racine d’Ecomapp, activer le virtualenv, installer les dépendances et lancer
la stack. Docker Desktop rend les services macOS accessibles à Prometheus via
`host.docker.internal`.

```bash
source .venv/bin/activate
python -m pip install -r services/gateway/requirements.txt
docker compose -f observability/compose.yml up -d
```

Démarrer les deux API dans des terminaux séparés avec la configuration MongoDB et
JWT du [guide Gateway](gateway.md). Dans les deux terminaux, définir
`OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318` avant la commande Uvicorn.
Sans cette variable, les métriques restent disponibles et les traces ne sont pas
exportées. Les ports API par défaut sont 8000 pour Catalog et 8080 pour la Gateway.

Si un port est occupé, choisir un port libre. Par exemple, pour une Gateway sur
18080, lancer Compose avec `AQUASAVE_GATEWAY_PORT=18080`, passer
`--port 18080` à Uvicorn et démarrer Vite avec
`GATEWAY_API_TARGET=http://127.0.0.1:18080 npm run dev`. Adapter de la même façon
`AQUASAVE_CATALOG_PORT` et `CATALOG_API_URL` si le port de Catalog change.
`AQUASAVE_PROMETHEUS_PORT`, `AQUASAVE_GRAFANA_PORT`, `AQUASAVE_OTLP_PORT` et
`AQUASAVE_JAEGER_PORT` changent les ports locaux de la stack. Si Prometheus ou Grafana
change de port, adapter respectivement `PROMETHEUS_URL` côté Gateway et
`VITE_GRAFANA_URL` côté React. Pour arrêter la stack sans effacer ses volumes,
utiliser `docker compose -f observability/compose.yml stop`.

| Interface | Adresse locale par défaut |
| --- | --- |
| Prometheus, cibles | [Targets](http://127.0.0.1:9090/targets) |
| Prometheus, alertes | [Alerts](http://127.0.0.1:9090/alerts) |
| Grafana | [AquaSave · Platform Observability](http://127.0.0.1:3000/d/aquasave-platform) |
| Jaeger | [Recherche de traces](http://127.0.0.1:16686/) |
| React | [Platform Observability](http://127.0.0.1:5173/#observability) |

## Métriques, alertes et traces

Prometheus collecte `/metrics` toutes les cinq secondes. Les scrapes, les contrôles
`/health` et le polling du résumé sont exclus du trafic HTTP mesuré. Les panels et
l’interface utilisent une fenêtre glissante de cinq minutes. Le nombre de requêtes
est estimé par `increase()`, et le p95 par les buckets de l’histogramme. Les erreurs
HTTP 5xx sont divisées par le trafic HTTP total. Grafana affiche aussi les erreurs
d’exécution GraphQL, qui peuvent être renvoyées dans une réponse HTTP 200.

| État | Condition |
| --- | --- |
| OK | Le scrape réussit et le service se déclare prêt |
| Dégradé | Le scrape réussit mais le contrôle de dépendance échoue, par exemple le ping MongoDB |
| Indisponible | Prometheus ne parvient pas à collecter le service |
| Inconnu | Il manque un échantillon de disponibilité ou de readiness |

L’alerte `AquaSaveServiceUnavailable` passe à l’état `firing` après 10 secondes de
défaillance continue observée, puis se résout au retour à la normale. Consulter
l’état dans Prometheus, Grafana ou React. Les notifications externes sont hors
périmètre de cette démonstration.

Pour obtenir un identifiant de trace, envoyer une requête GraphQL à la Gateway et
lire l’en-tête `X-Trace-ID`.

```bash
curl -i http://127.0.0.1:8080/graphql \
  -H 'Content-Type: application/json' \
  --data '{"query":"{ products(active: true) { product_id name } }"}'
```

Ouvrir cette trace dans Jaeger ou Grafana Explore avec la source **AquaSave Traces**.
Le contexte W3C est transmis à Catalog par la Gateway. Une trace normale comprend
le span HTTP entrant Gateway, l’appel HTTP sortant vers Catalog, le span HTTP de
Catalog et le span d’exécution GraphQL. Les spans ne stockent ni corps GraphQL,
ni variables, ni jetons. Les journaux d’erreur HTTP incluent l’identifiant de trace
lorsqu’une trace est échantillonnée.

## Tests et panne contrôlée

```bash
CATALOG_TEST_MONGO=1 python -m unittest discover -s tests -v
docker compose -f observability/compose.yml exec -T prometheus \
  promtool test rules /etc/prometheus/aquasave/alerts.test.yml
cd frontend
npm test
npm run build
```

Pour exécuter la démonstration réelle, garder MongoDB AquaSave et la stack
d’observabilité en fonctionnement. Charger les variables MongoDB comme dans le guide
Gateway. Les ports Catalog et Gateway doivent être libres puisque le script lance
ses propres processus. Exécuter depuis la racine avec les mêmes variables de ports
que lors du démarrage de Compose.

```bash
python -m observability.demo --hold-seconds 10 --evidence observability/evidence.json
```

Le script initialise une base portant un nom de test unique, vérifie le tableau
de bord Grafana, les métriques scrappées et la chaîne de spans Jaeger. Il arrête son
processus Catalog, exige un HTTP 502 via la Gateway et attend l’alerte active. Il
redémarre le processus, vérifie la lecture GraphQL et la résolution de l’alerte,
puis arrête ses processus et retire uniquement la base de test qu’il a créée.
`--hold-seconds` laisse du temps pour observer l’alerte et le retour à l’état OK
depuis Grafana ou React. Les API de démonstration s’arrêtent à la fin du scénario.

## Intégration avec Ameni et Idriss

Pour Orders, Inventory et Payments, convenir avec Ameni des endpoints `/metrics`
et `/health`, des labels par service et des contrôles de readiness utiles. Déclarer
ensuite leurs cibles Prometheus, étendre les sélecteurs du tableau de bord et
conserver le contexte W3C transmis par la Gateway si leurs services exportent des
traces OTLP. Les URLs amont de la Gateway sont déjà configurables.

Pour Kafka, Spark et le Lakehouse, convenir avec Idriss des exporters, des cibles et
des unités avant d’ajouter les panneaux. Le point d’entrée OTLP HTTP du Collector
est disponible pour les futurs spans. Les signaux Kafka et Spark devront être
exposés à Prometheus selon leurs propres contrats, notamment le lag par groupe et
le retard des traitements. La supervision actuelle porte sur Gateway et Catalog.

## Preuves de la recette

Le [relevé JSON](../observability/evidence.json) contient les données renvoyées par
Prometheus, les valeurs du panneau Grafana et les relations parent-enfant de la trace.
Les captures React montrent [Catalog indisponible](../observability/evidence/catalog-indisponible.png)
avec son alerte et [Catalog rétabli](../observability/evidence/catalog-retabli.png).
