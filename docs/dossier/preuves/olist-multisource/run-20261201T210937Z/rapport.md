# Preuve multisource Olist : KPI par date et catégorie

État : **OK**.

Le KPI est recalculé depuis les CSV d'origine, en Python pur, puis comparé ligne par ligne à `consumption/olist_sales_daily`.

- Lignes (date, catégorie) : 18928 attendues, 18928 dans le lake ; 0 absentes, 0 en trop, 0 différentes.
- Totaux attendus : {'articles': 112101, 'revenue_cents': 1349440074, 'freight_cents': 224112629}.
- Totaux du lake : {'articles': 112101, 'revenue_cents': 1349440074, 'freight_cents': 224112629}.
- Doublons : 0 dans le KPI, 0 dans `curated/olist/sales`.
- Quarantaine du staging : {'geolocation': 27}. Aucune commande, aucun article et aucun produit n'y est : le recalcul sur tous les CSV est donc comparable.

## Commandes connues

| Commande | Statut | Achat (São Paulo) | Date UTC attendue | Date UTC lake | Vente attendue | Vente lake | Articles (source = lake) | État |
|---|---|---|---|---|---|---|---|---|
| e481f51cbdc54678b7cc49136f2d6af7 | delivered | 2017-10-02 10:56:33 | 2017-10-02 | 2017-10-02 | True | True | [(1, 'housewares', 2999)] | OK |
| 00310b0c75bb13015ec4d82d341865a4 | canceled | 2018-08-15 14:29:08 | 2018-08-15 | 2018-08-15 | False | False | [(1, 'housewares', 3990)] | OK |
| 00048cc3ae777c65dbb7d2a0634bc1ea | delivered | 2017-05-15 21:42:34 | 2017-05-16 | 2017-05-16 | True | True | [(1, 'housewares', 2190)] | OK |
