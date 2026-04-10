import { describe, it, expect } from 'vitest'
import { countSelectedImageFiles, QUERY_IMAGE_MIME_TYPES } from './queryUpload'

describe('countSelectedImageFiles', () => {
  it('returns 0 for empty or non-array', () => {
    expect(countSelectedImageFiles([])).toBe(0)
    expect(countSelectedImageFiles(null)).toBe(0)
  })

  it('counts only image/* types in allowlist', () => {
    const list = [
      { originFileObj: new File(['x'], 'a.jpg', { type: 'image/jpeg' }) },
      { originFileObj: new File(['x'], 'b.pdf', { type: 'application/pdf' }) },
      { originFileObj: new File(['x'], 'c.png', { type: 'image/png' }) },
    ]
    expect(countSelectedImageFiles(list)).toBe(2)
    expect(QUERY_IMAGE_MIME_TYPES).toContain('image/webp')
  })
})
