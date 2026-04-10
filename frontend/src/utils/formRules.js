/** @param {boolean} required */
export function passwordRules(required = true) {
  const rules = []
  if (required) {
    rules.push({ required: true, message: '请输入密码' })
  }
  rules.push({ min: 8, message: '密码至少 8 位' })
  rules.push({
    pattern: /^(?=.*[A-Za-z])(?=.*\d).+$/,
    message: '密码需同时包含字母与数字',
  })
  return rules
}

export function alertEmailsRule() {
  return {
    validator(_, value) {
      if (value == null || String(value).trim() === '') return Promise.resolve()
      const parts = String(value)
        .split(/[,;]/)
        .map((s) => s.trim())
        .filter(Boolean)
      const emailRe = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
      for (const p of parts) {
        if (!emailRe.test(p)) {
          return Promise.reject(new Error(`邮箱格式无效：${p}`))
        }
      }
      return Promise.resolve()
    },
  }
}
