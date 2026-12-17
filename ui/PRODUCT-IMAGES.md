# Visuels produits AquaSave

Le catalogue canonique contient 24 produits de démonstration (1001 à
1024), dont les tableaux `images` sont vides. Les resolvers GraphQL
n’exposent pas ce champ. Le frontend ajoute une illustration de studio
originale générée pour chaque référence, sans modifier la base ou les
contrats HTTP. Les illustrations ne représentent aucune marque tierce.
Les caractéristiques contractuelles restent celles de la fiche produit.

Le composant `ProductImage` associe l’identifiant GraphQL aux WebP dans
`public/images/products/` et à une description alternative. Le registre `src/product-images.js`
est la source de référence des alternatives. Conserver l’identifiant
lorsqu’un visuel change. Pour un nouvel identifiant, ajouter explicitement
son chemin et son alternative dans le registre. Le fallback textuel
est utilisé quand l’illustration manque ou échoue au chargement.

Si les images doivent être gérées depuis le catalogue à l’avenir,
ajouter un champ GraphQL de lecture facultatif `images`, contenant
`url` et `alt`. Les documents anciens peuvent renvoyer une liste vide,
et les sélections existantes restent valides. Une migration additive
pourra enrichir les documents canoniques par identifiant, sans écraser
les champs métier. Les mutations devront préserver un champ image omis.
