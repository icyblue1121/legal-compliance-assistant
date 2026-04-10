/**
 * 判断表格行是否对应当前登录管理员（用于禁用删除自己等操作）。
 * @param {{ adminId?: number | null, username?: string | null }} current
 * @param {{ id?: number, username?: string }} row
 */
export function isCurrentAdminRow(current, row) {
  const { adminId, username } = current || {}
  if (adminId != null && row?.id === adminId) return true
  if (username && row?.username === username) return true
  return false
}
