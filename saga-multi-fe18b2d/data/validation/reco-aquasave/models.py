"""Compare des modèles d'embedding sur les fiches du catalogue : part des 4 voisins de la même catégorie.

Sert à justifier le modèle embarqué dans l'image. Les autres modèles sont téléchargés dans le conteneur (3,2 Go), d'où
HF_HUB_OFFLINE=0. Lancer depuis la racine du dépôt, MinIO démarré :
docker compose run --rm --no-deps -e HF_HUB_OFFLINE=0 -e PYTHONPATH=/app:/validation
  -v ./data/validation/reco-aquasave:/validation:ro --entrypoint python reco-aquasave /validation/models.py
"""
import json
import time

from fastembed import TextEmbedding

from check import cosine, nearest, same_category, text
from load_catalog import SOURCE_FILE

MODELS = ["sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
          "sentence-transformers/paraphrase-multilingual-mpnet-base-v2", "intfloat/multilingual-e5-large"]
SIZES = {m["model"]: m["size_in_GB"] for m in TextEmbedding.list_supported_models()}

products = {p["product_id"]: p for p in json.loads(SOURCE_FILE.read_text(encoding="utf-8"))["products"]}
active = sorted(p for p, product in products.items() if product["status"] == "active")
category = {p: product["category"] for p, product in products.items()}
for name in MODELS:
    # Les modèles e5 attendent un préfixe devant chaque texte.
    prefix = "query: " if "e5" in name else ""
    model = TextEmbedding(name, cache_dir="/tmp/models")
    start = time.perf_counter()
    vectors = dict(zip(products, model.embed([prefix + text(p) for p in products.values()])))
    seconds = time.perf_counter() - start
    sim = {p: {q: cosine(vectors[p], vectors[q]) for q in products if q != p} for p in products}
    rate = same_category(nearest(sim, active), category)
    print(f"modele={name} taille_go={SIZES[name]} dimensions={len(vectors[active[0]])} calcul_s={seconds:.2f} "
          f"meme_categorie={rate:.1%}", flush=True)
