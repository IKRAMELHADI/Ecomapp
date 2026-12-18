# Objectifs de latence, de débit et de capacité (D6c)

Exécution UTC : 20261217T234901Z. **9 objectifs atteints sur 9.**

Les mesures de latence et de débit viennent du dernier run réussi de chaque preuve. La capacité est mesurée pendant ce run.

| Famille | Indicateur | Cible | Source de la cible | Mesure | Atteint | Preuve |
|---|---|---|---|---|---|---|
| Latence | événement → KPI (depuis l'envoi dans Kafka), p95 | < 5 s | logistics, énoncé | 3.82 s (lot toutes les 2 s) | oui | `data/validation/streaming/run-20261217T232145Z` |
| Latence | fraîcheur du KPI servi par l'API | < 60 s | analyst, énoncé | p95 3.85 s ; âge 8.5 s après une panne | oui | `data/validation/streaming/run-20261217T232145Z, data/validation/metriques/run-20261217T231142Z` |
| Latence | temps de réponse de l'API Dashboard, p95 | < 500 ms | analyst, énoncé | 19.0 ms | oui | `data/validation/dashboard-api/run-20261217T223923Z` |
| Latence | panne du job des KPI → alerte | < 10 s | admin, énoncé | 2.5 s | oui | `data/validation/metriques/run-20261217T231142Z` |
| Latence | reprise après un arrêt brutal (retard rattrapé) | < 30 s | service_account, énoncé | 26.2 s (T09, 25/s) ; 21.5 s après 60 s de panne à 50/s | oui | `data/validation/T09/run-20261217T223924Z, data/validation/metriques/run-20261217T231142Z` |
| Débit | lag Kafka en régime normal | < 1 000 messages | admin, énoncé | max 262 | oui | `data/validation/streaming/run-20261217T232145Z` |
| Débit | débit soutenu sans retard qui s'accumule | 50 événements/s | équipe (débit de démo) | 49.9/s mesurés, lag revenu à 0 | oui | `data/validation/metriques/run-20261217T231142Z` |
| Débit | rattrapage d'un retard (raw, staging et KPI ensemble) | ≥ 500 messages/s | équipe : 10 × le débit de démo | 18665 messages/s (1056439 en 56.6 s) | oui | `data/validation/raw-staging/run-20261217T232725Z` |
| Capacité | conservation prévue (raw et quarantaine 30 j, staging 1 an) à 5 événements/s | ≤ la moitié du disque libre | équipe | 19.2 Go pour 466.2 Go disponibles ; débit moyen tenable : 121 événements/s | oui | `data/validation/objectifs/run-20261217T234901Z` |

## Capacité

| Zone | Objets | Taille |
|---|---|---|
| raw | 2379 | 1.4 Go |
| staging | 2263 | 2.4 Go |
| curated | 899 | 163.0 Mo |
| consumption | 57715 | 397.5 Mo |
| checkpoints | 70084 | 140.9 Mo |

| Table | Lignes | Taille (version courante) | Octets par ligne | Part du trafic | Par jour à 5/s | Conservation |
|---|---|---|---|---|---|---|
| `raw/kafka_events` | 178619 | 19.2 Mo | 108 | 100.0% | 46.5 Mo | 30 j |
| `staging/events` | 169635 | 20.2 Mo | 119 | 95.0% | 48.8 Mo | 365 j |
| `staging/quarantine_events` | 306 | 0.0 Mo | 96 | 0.2% | 0.1 Mo | 30 j |

Disque de MinIO : 932.4 Go libres sur 1081.1 Go.
