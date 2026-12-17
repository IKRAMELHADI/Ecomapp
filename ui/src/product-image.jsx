import React, { useState } from 'react'

import { productImage } from './product-images.js'

export function ProductImage({ product, eager = false }) {
  const image = productImage(product.product_id)
  const [failedSource, setFailedSource] = useState(null)
  if (!image || failedSource === image.src) return <div className="product-image image-unavailable">Visuel indisponible</div>
  return <img className="product-image" src={image.src} alt={image.alt} width="384" height="512"
    loading={eager ? 'eager' : 'lazy'} decoding="async" onError={() => setFailedSource(image.src)} />
}
