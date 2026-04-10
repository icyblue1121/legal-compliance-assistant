/** 与后台 ALLOWED_TYPES 中的图片 MIME 一致 */
export const QUERY_IMAGE_MIME_TYPES = ['image/jpeg', 'image/png', 'image/webp']

/**
 * Ant Design Upload fileList 中，统计用户选择的图片文件数量（用于多图策略提示）。
 * @param {Array<{ originFileObj?: File }>} fileList
 */
export function countSelectedImageFiles(fileList) {
  if (!Array.isArray(fileList)) return 0
  return fileList.filter((f) => {
    const t = f?.originFileObj?.type || ''
    return QUERY_IMAGE_MIME_TYPES.includes(t)
  }).length
}
