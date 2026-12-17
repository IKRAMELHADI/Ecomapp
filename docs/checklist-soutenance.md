# Checklist de soutenance · AquaSave BC1

[Guide opérateur](demo-soutenance.md) · [Critères](matrice-evaluation-finale.md) · [Audit](audit-final-rncp.md)

## Décisions avant présentation

- [ ] **Ikram et Ameni** — même JWT à six rôles, GET admin Orders 200, POST valide admin 201 puis rejeu 200, POST analyst 403 par Gateway. Publier les routes Inventory nécessaires avec droits distincts.
- [ ] **Collectif** — convenir du rattachement serveur sujet → client. Vérifier la commande légitime de A et le refus de celle de B sur liste, détail et pagination. Tant que ce point est ouvert, annoncer la boutique assistée.
- [ ] **Idriss et équipe** — conserver `iat`, le compte dashboard en lecture seule et les champs optionnels d’allocation. Rejouer sur le Compose commun versionné, un seul Kafka. Conserver les cinq cibles Prometheus et importer [la vue métier](preuves-soutenance/metier.json) si son UID de source reste `aquasave-prometheus`.
- [ ] **Ikram** — relier les écrans Orders et Logistics à la bonne API. En attendant, ouvrir la façade locale dans un onglet distinct.
- [ ] **Ameni** — présenter les mesures défavorables, le seuil de ±1 centavo et les limites de la reprise. Ne pas annoncer de haute disponibilité. En cas de retour du timeout Payments, conserver le diagnostic et rejouer la suite isolément.

## Avant l’entrée du jury

- [ ] Vérifier versions, JAR, dépendances, Docker et ports libres 8765, 15173, 28765, 19090 et 13000. Aucun arrêt de service préexistant.
- [ ] Préparer A jusqu’à la pause, noter son identifiant et son dossier de rejeu. Contrôler `Pipeline passed`, `Recovery OK`, les cinq valeurs à 1 et les 12 événements. Ajuster la plage horaire Grafana.
- [ ] Ouvrir B dans deux profils Chrome, quatre produits disponibles. Préparer C pour les lectures SQL et le test analyst. Masquer secrets, cookies et en-têtes.
- [ ] Garder en local [la trace HTTP](preuves-soutenance/collectif.txt), [les offsets](preuves-soutenance/pipeline.json), [les plans](preuves-soutenance/coherence.json), [la panne](preuves-soutenance/metier.png), [la compensation](preuves-soutenance/smartstock_ui.json) et [la crise](preuves-soutenance/digital-twin/crise.png).
- [ ] Annoncer la provenance de chaque résultat, direct ou enregistré. Relancer B à neuf avant le jumeau. Vérifier le mode du conseiller à chaque réponse.

## Sortie

- [ ] Entrée dans A et Ctrl+C dans B. Vérifier `docker ps`. Conserver uniquement les pièces choisies et ne diffuser aucune configuration temporaire.
- [ ] En cas d’écart, consigner le SHA, l’étape, l’attendu et le résultat. Un refus prévu valide un droit. Le 401 admin Gateway demeure un échec d’intégration.
