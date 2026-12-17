const descriptions = Object.freeze({
  1001: 'Mousseur cylindrique en chrome',
  1002: 'Mousseur chromé sur rotule',
  1003: 'Douchette à main en acier',
  1004: 'Limiteur de douche fileté en laiton',
  1005: 'Vanne de douche chromée à bouton poussoir',
  1006: 'Sablier de douche sur support mural',
  1007: 'Sac transparent à graduations bleues',
  1008: 'Pistolet d’arrosage vert à gâchette',
  1009: 'Joints et rondelles de plusieurs diamètres',
  1010: 'Embout chromé avec sélecteur de jet',
  1011: 'Débitmètre d’arrosage avec écran numérique',
  1012: 'Pluviomètre transparent sur piquet',
  1013: 'Humidimètre de sol à cadran et sonde',
  1014: 'Tuyau, raccords et goutteurs pour balcon',
  1015: 'Tuyau noir poreux enroulé',
  1016: 'Programmateur numérique à raccord fileté',
  1017: 'Cuve anthracite avec robinet en laiton',
  1018: 'Collecteur de gouttière et son panier filtrant',
  1019: 'Arrosoir vert avec pomme',
  1020: 'Couvercle rond avec grille filtrante',
  1021: 'Alarme de fuite ronde et blanche',
  1022: 'Détecteur blanc avec sonde déportée',
  1023: 'Compteur d’eau en laiton avec écran et antenne',
  1024: 'Vanne manuelle en laiton avec levier bleu',
})

export function productImage(productId) {
  const id = String(productId)
  if (!Object.hasOwn(descriptions, id)) return null
  return { src: `/images/products/${id}.webp`, alt: descriptions[id] }
}
