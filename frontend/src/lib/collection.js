export function parseCollectionResponse(result, collectionKey, pageSize) {
  if (Array.isArray(result)) {
    const total = result.length
    return {
      items: result,
      total,
      totalPages: Math.max(1, Math.ceil(total / Math.max(pageSize, 1))),
    }
  }

  if (result && typeof result === 'object') {
    const rawItems = result[collectionKey] || result.content
    const items = Array.isArray(rawItems) ? rawItems : []
    const total = result.totalElements || result.total || items.length

    return {
      items,
      total,
      totalPages: Math.max(1, Math.ceil(total / Math.max(pageSize, 1))),
    }
  }

  return {
    items: [],
    total: 0,
    totalPages: 1,
  }
}
