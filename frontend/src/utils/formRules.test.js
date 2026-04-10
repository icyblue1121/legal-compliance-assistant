import { describe, it, expect } from 'vitest'
import { passwordRules, alertEmailsRule } from './formRules'

describe('passwordRules', () => {
  it('包含 required、最小长度与字母数字组合校验', () => {
    const rules = passwordRules(true)
    expect(rules.some((r) => r.required)).toBe(true)
    expect(rules.some((r) => r.min === 8)).toBe(true)
    const patternRule = rules.find((r) => r.pattern)
    expect(patternRule).toBeDefined()
    expect(patternRule.pattern.test('ab1')).toBe(true)
    expect(patternRule.pattern.test('longenough1')).toBe(true)
    expect(patternRule.pattern.test('onlyletters')).toBe(false)
    expect(patternRule.pattern.test('12345678')).toBe(false)
  })

  it('非必填时不加入 required', () => {
    const rules = passwordRules(false)
    expect(rules.some((r) => r.required)).toBe(false)
  })
})

describe('alertEmailsRule', () => {
  const rule = alertEmailsRule()

  it('空值通过', async () => {
    await expect(rule.validator(null, '')).resolves.toBeUndefined()
    await expect(rule.validator(null, null)).resolves.toBeUndefined()
    await expect(rule.validator(null, '  ')).resolves.toBeUndefined()
  })

  it('逗号/分号分隔的有效邮箱通过', async () => {
    await expect(
      rule.validator(null, 'a@b.co, c@d.co; e@f.co'),
    ).resolves.toBeUndefined()
  })

  it('含无效片段时拒绝', async () => {
    await expect(rule.validator(null, 'not-an-email')).rejects.toThrow(/邮箱格式无效/)
  })
})
