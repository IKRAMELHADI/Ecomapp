# AquaSave — Assistant d’achat

Dans l’onglet **Catalog**, ouvrir **Assistant d’achat**. Poser une question, puis
choisir éventuellement une catégorie ou un budget maximum en euros. Pour comparer,
le demander dans la question ou cocher **Comparer les résultats**. La comparaison
reprend les noms, prix, descriptions et attributs de quatre fiches au maximum.
Une recherche simple affiche jusqu’à six produits. Chaque résultat ouvre la fiche
complète de Catalog.

Exemples pour le jeu de démonstration AquaSave.

- Quel produit pour détecter une fuite sous mon évier pour moins de 35 € ?
- Compare le détecteur de fuite et le mousseur pour un budget de 35 €.
- Quel produit pour mon robinet avec un budget entre 5 et 15 € ?

Les critères de prix s’appliquent en centimes. Le plus strict des maxima renseignés
dans le formulaire et dans la question est conservé. En cas de filtre sans résultat,
l’interface l’indique. Les produits archivés sont exclus. Le stock, les délais de
livraison et les économies d’eau calculées sont hors du périmètre.

## Configurer le modèle

Le modèle est facultatif. La Gateway envoie un format Chat Completions
`response_format` de type `json_schema` avec `strict: true`. La recette utilise
**Qwen2.5 1,5B Instruct Q4_K_M** et **llama.cpp b13171** en local.
[Modèle GGUF officiel](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF)
· [Formats JSON de llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)

Lancer le serveur local dans un terminal en adaptant le chemin du fichier GGUF.

```bash
llama-server -m /chemin/qwen2.5-1.5b-instruct-q4_k_m.gguf \
  --host 127.0.0.1 --port 11435 --alias qwen2.5-local \
  --ctx-size 2048 --parallel 1 --temp 0 -ngl 0 -t 4
```

Dans le terminal de la Gateway, charger la configuration AquaSave puis définir
les paramètres du modèle avant de lancer Uvicorn. llama.cpp local n’exige
aucune clé. Pour un fournisseur qui l’exige, injecter `SHOPPING_MODEL_API_KEY`
uniquement dans l’environnement serveur.

```bash
export SHOPPING_MODEL_BASE_URL=http://127.0.0.1:11435/v1
export SHOPPING_MODEL_NAME=qwen2.5-local
python -m uvicorn services.gateway.app:app --host 127.0.0.1 --port 8080
```

La Gateway utilise un endpoint défini par l’opérateur. Le navigateur envoie la
question à AquaSave uniquement. Si un modèle est configuré, la Gateway transmet
la question et une consigne d’interprétation au fournisseur. Choisir un fournisseur
autorisé à traiter ces questions et utiliser HTTPS pour un modèle distant.
Les fiches du catalogue, le JWT AquaSave et les identifiants MongoDB restent dans
AquaSave. La clé fournisseur ne doit pas figurer dans une variable `VITE_*`,
dans les journaux ni dans Git.

En cas d’absence de configuration, d’échec HTTP, de délai dépassé, de refus du
modèle, de réponse tronquée ou de validation échouée, le même endpoint extrait les
mots-clés localement. L’interface affiche alors **Recherche classique**. Un
fournisseur qui ne prend en charge que `json_object` bascule également dans ce
mode s’il refuse le schéma strict. Une indisponibilité du catalogue est
signalée comme une erreur, sans produits de remplacement.

## Architecture et contrat

```mermaid
flowchart LR
    UI[React Catalog] -->|POST /assistant/shopping| GW[API Gateway]
    GW -.->|Question vers Chat Completions| LM[Modèle configurable]
    GW -->|Lecture GraphQL des produits actifs| CAT[Catalog Service]
    CAT --> MDB[(MongoDB)]
```

Le modèle renvoie seulement une intention de recherche ou de comparaison et au
plus six termes de 1 à 40 caractères. La Gateway génère le schéma envoyé au
modèle depuis la même définition Pydantic qu’elle utilise pour valider la réponse.
Elle rejette les champs supplémentaires, les types inattendus, les termes vides
et les réponses incomplètes. Elle construit ensuite la requête GraphQL avec les
mots-clés et la catégorie comme variables. Catalog lit MongoDB.
La Gateway applique les bornes de prix et vérifie le statut actif avant de classer
les résultats par correspondance avec les fiches, puis par prix. Les justifications
sont construites à partir des mots trouvés dans le titre ou la description et des
filtres satisfaits. Le texte brut du modèle n’est jamais renvoyé au navigateur.

`POST /assistant/shopping` est une lecture publique qui utilise un quota séparé
par IP. Le défaut est de 12 requêtes par fenêtre de 60 secondes, réglable avec
`GATEWAY_ASSISTANT_LIMIT` et la fenêtre Gateway existante
`GATEWAY_WINDOW_SECONDS`. Le proxy Vite transmet `/assistant` à la Gateway.
Le serveur de déploiement doit faire de même. Le fournisseur est limité à 8
secondes par demande. Les services Orders, Inventory et Payments n’interviennent
pas dans ce trajet.

```bash
curl -fsS http://127.0.0.1:8080/assistant/shopping \
  -H 'Content-Type: application/json' \
  --data '{"question":"Compare le détecteur de fuite et le mousseur","max_price_cents":3500}'
```

Le champ `mode` indique `model` ou `classic`. Les fiches sont dans
`items[].product`. Une question invalide renvoie 422, un quota dépassé 429 et un
catalogue inaccessible 503.

## Vérification

```bash
python -m unittest discover -s tests -p test_shopping.py -v
CATALOG_TEST_MONGO=1 python -m unittest discover -s tests -v
cd frontend
npm test
npm run build
```

### Rejouer les mesures avec le catalogue réel

Charger la configuration MongoDB utilisée par Catalog. Le script lit les fiches
via GraphQL et directement dans MongoDB. Il vérifie qu’elles correspondent, y
compris le prix, les attributs et le statut, puis contrôle chaque résultat et
compare l’instantané MongoDB en fin de recette. Il n’écrit aucun produit.

Sur le jeu de démonstration AquaSave, sept scénarios couvrent fuites,
économies d’eau, fourchettes de prix, comparaisons, budget trop bas et recherche
d’une fiche archivée. Pour trois passages puis un passage en repli, lancer la
Gateway avec `GATEWAY_ASSISTANT_LIMIT=40` le temps de la recette locale afin
de rester sous son quota. L’URL peut aussi viser le proxy Vite.

```bash
python -m scripts.shopping_rehearsal --gateway-url http://127.0.0.1:8080 \
  --expect-mode model --repeat 3 --provider-label 'Qwen2.5 1.5B Q4_K_M / llama.cpp' \
  --evidence docs/shopping-model-evidence.json

# Arrêter uniquement le processus llama.cpp de la recette. Garder la Gateway et Catalog.
python -m scripts.shopping_rehearsal --gateway-url http://127.0.0.1:8080 \
  --expect-mode classic --expect-fallback model_unavailable \
  --evidence docs/shopping-classic-evidence.json
```

Les relevés mesurent l’aller-retour HTTP de l’assistant pour chaque question et
indiquent les valeurs minimum, médiane et maximum. Ils enregistrent les identifiants
et les prix des fiches renvoyées. Une recette peut échouer si le catalogue local
ne contient pas le jeu attendu ou change pendant la mesure. Ne pas modifier le
catalogue pour forcer un résultat.

| Recette sur le Mac de test | Requêtes | Min. | Médiane | Max. |
| --- | ---: | ---: | ---: | ---: |
| [Qwen2.5 1,5B avec llama.cpp et schéma strict](shopping-model-evidence.json) | 21 | 573 ms | 773 ms | 1 331 ms |
| [Recherche classique après arrêt de llama.cpp](shopping-classic-evidence.json) | 7 | 5,5 ms | 6,1 ms | 17,3 ms |

Les deux relevés utilisent le même catalogue MongoDB. Le seul produit archivé a
été exclu et le budget inférieur à 1 € a donné une liste vide. Le passage au
mode classique et la conservation du budget ont aussi été vérifiés dans Chrome.

### Limites

Le schéma contraint la structure. La qualité des mots-clés et le choix de
l’intention dépendent toujours du modèle et du vocabulaire des fiches. Le classement
reste une recherche textuelle et peut renvoyer une fiche partiellement pertinente
ou aucun résultat. La Gateway vérifie les prix, le statut actif et les champs
du catalogue indépendamment des mots proposés. La latence dépend du matériel,
du temps de chargement du modèle et de la taille de la question. Le délai
fournisseur de huit secondes déclenche le repli classique.
