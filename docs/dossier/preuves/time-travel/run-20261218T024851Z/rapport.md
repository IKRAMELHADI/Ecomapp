# Time travel sur le KPI Olist

Lancé le 2026-12-18 02:48:51 UTC sur `s3a://consumption/olist_sales_daily`. État : **OK**.

Incident simulé : le KPI est réécrit sans exclure les commandes annulées et indisponibles.

| | Version | Lignes | Commandes | CA (centavos) |
|---|---|---|---|---|
| Avant l'incident | 5 | 18928 | 99002 | 1349440074 |
| Incident | 6 | 18981 | 99470 | 1359164370 |
| Après RESTORE | 7 | 18928 | 99002 | 1349440074 |

RESTORE en 2799 ms.

## Couples date et catégorie les plus touchés

| Date | Catégorie | Écart (centavos) |
|---|---|---|
| 2018-07-12 | cool_stuff | 919980 |
| 2017-08-17 | cool_stuff | 264900 |
| 2018-08-06 | home_appliances_2 | 235000 |
| 2017-06-18 | auto | 199999 |
| 2018-07-23 | electronics | 186480 |

## Contrôles

| Contrôle | Valeur | État |
|---|---|---|
| l'incident se voit en comparant à la version précédente | 447 lignes du KPI changées ou ajoutées, CA 1349440074 -> 1359164370 centavos | OK |
| la version d'avant l'incident se lit par numéro et par date | version 5 et état au 2026-12-18 02:48:57 : écart (0, 0) | OK |
| après RESTORE la table est identique à la version d'avant | écart ligne à ligne (0, 0), CA 1349440074 | OK |
| l'historique garde l'incident et la restauration | opérations WRITE -> RESTORE, version 6 toujours lisible (CA 1359164370) | OK |