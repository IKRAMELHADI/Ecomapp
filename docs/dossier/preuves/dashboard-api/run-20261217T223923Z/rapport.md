# Preuve de l'API Dashboard

Lancée le 2026-12-17 22:39:23 UTC contre `http://dashboard-api:8000/v1/dashboard/summary`. État : **OK**.

| Contrôle | État |
|---|---|
| accès refusés et autorisés comme attendu | OK |
| chiffres de l'API égaux au recalcul depuis la table, pour chaque jour | OK |
| latence p95 sous 500 ms | OK |

## Accès

| Cas | Attendu | Obtenu |
|---|---|---|
| sans jeton | 401 | 401 |
| jeton expiré | 401 | 401 |
| mauvaise signature | 401 | 401 |
| service_account | 403 | 403 |
| analyst | 200 | 200 |
| logistics | 200 | 200 |

## Chiffres par jour (commandes, chiffre d'affaires en centimes)

| Jour | API | Recalcul depuis la table | Heures | État |
|---|---|---|---|---|
| 2026-12-16 | 20257, 146236900 | 20257, 146236900 | 3 | OK |
| 2026-12-17 | 16, 14590 | 16, 14590 | 6 | OK |

## Latence

300 appels successifs sur le jour le plus chargé (2026-12-16) : p50 15.1 ms, p95 19.0 ms, max 28.0 ms. Objectif de l'énoncé : p95 < 500 ms.

Lecture de la table (version 687), médiane de 30 : 15.2 ms en rouvrant la table à chaque appel, 5.3 ms avec l'objet gardé en mémoire et rafraîchi.
