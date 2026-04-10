import { describe, it, expect } from 'vitest'
import { isCurrentAdminRow } from './adminIdentity'

describe('isCurrentAdminRow', () => {
  it('adminId 匹配时视为当前用户', () => {
    expect(
      isCurrentAdminRow({ adminId: 5, username: 'root' }, { id: 5, username: 'other' }),
    ).toBe(true)
  })

  it('username 匹配时视为当前用户', () => {
    expect(
      isCurrentAdminRow({ adminId: null, username: 'alice' }, { id: 9, username: 'alice' }),
    ).toBe(true)
  })

  it('均不匹配则 false', () => {
    expect(
      isCurrentAdminRow({ adminId: 1, username: 'a' }, { id: 2, username: 'b' }),
    ).toBe(false)
  })
})
