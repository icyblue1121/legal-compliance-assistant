import React, { useCallback, useEffect, useState } from 'react'
import { Table, Button, Modal, Form, Input, Select, message, Tag, Alert, Space } from 'antd'
import { api } from '../../../utils/api'
import { useAuthStore } from '../../../store/auth'
import { passwordRules } from '../../../utils/formRules'
import { isCurrentAdminRow } from '../../../utils/adminIdentity'

export default function AccountsPage() {
  const role = useAuthStore((s) => s.role)
  const username = useAuthStore((s) => s.username)
  const adminId = useAuthStore((s) => s.adminId)
  const isSuper = role === 'super_admin'

  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState(null)
  const [open, setOpen] = useState(false)
  const [pwdOpen, setPwdOpen] = useState(false)
  const [pwdTarget, setPwdTarget] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [form] = Form.useForm()
  const [pwdForm] = Form.useForm()

  const load = useCallback(() => {
    setLoading(true)
    setLoadError(null)
    api
      .get('/admin/admins')
      .then((res) => setRows(Array.isArray(res.data) ? res.data : []))
      .catch((e) => {
        const d = e.response?.data?.detail
        setLoadError(typeof d === 'string' ? d : '加载失败（需超级管理员）')
        message.error(typeof d === 'string' ? d : '加载失败')
      })
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const isCurrentUser = (r) =>
    isCurrentAdminRow({ adminId, username }, r)

  const create = async () => {
    try {
      const v = await form.validateFields()
      setSubmitting(true)
      await api.post('/admin/admins', v)
      message.success('已创建')
      setOpen(false)
      form.resetFields()
      load()
    } catch (e) {
      if (e?.errorFields) return
      message.error(e.response?.data?.detail || '创建失败')
    } finally {
      setSubmitting(false)
    }
  }

  const setActive = (r, active) => {
    const verb = active ? '启用' : '停用'
    Modal.confirm({
      title: `${verb}账号「${r.username}」？`,
      okText: verb,
      okButtonProps: active ? {} : { danger: true },
      onOk: async () => {
        try {
          await api.put(`/admin/admins/${r.id}`, { is_active: active })
          message.success(`已${verb}`)
          load()
        } catch (e) {
          message.error(e.response?.data?.detail || `${verb}失败`)
          throw e
        }
      },
    })
  }

  const remove = (r) => {
    if (isCurrentUser(r)) {
      message.warning('不能删除当前登录账号')
      return
    }
    Modal.confirm({
      title: `删除账号「${r.username}」？`,
      content: '此操作不可恢复。',
      okText: '删除',
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.delete(`/admin/admins/${r.id}`)
          message.success('已删除')
          load()
        } catch (e) {
          message.error(e.response?.data?.detail || '删除失败')
          throw e
        }
      },
    })
  }

  const openResetPwd = (r) => {
    setPwdTarget(r)
    pwdForm.resetFields()
    setPwdOpen(true)
  }

  const resetPwd = async () => {
    if (!pwdTarget) return
    try {
      const v = await pwdForm.validateFields()
      setSubmitting(true)
      await api.put(`/admin/admins/${pwdTarget.id}`, { password: v.password })
      message.success('密码已重置')
      setPwdOpen(false)
      setPwdTarget(null)
      pwdForm.resetFields()
    } catch (e) {
      if (e?.errorFields) return
      message.error(e.response?.data?.detail || '重置失败')
    } finally {
      setSubmitting(false)
    }
  }

  const changeRole = (r, newRole) => {
    Modal.confirm({
      title: `将「${r.username}」角色改为 ${newRole}？`,
      onOk: async () => {
        try {
          await api.put(`/admin/admins/${r.id}`, { role: newRole })
          message.success('角色已更新')
          load()
        } catch (e) {
          message.error(e.response?.data?.detail || '更新失败')
          throw e
        }
      },
    })
  }

  const columns = [
    { title: 'ID', dataIndex: 'id', width: 60 },
    { title: '用户名', dataIndex: 'username' },
    {
      title: '角色',
      dataIndex: 'role',
      render: (r, rec) =>
        isSuper && !isCurrentUser(rec) ? (
          <Select
            size="small"
            value={r}
            style={{ width: 130 }}
            options={[
              { value: 'reviewer', label: 'reviewer' },
              { value: 'super_admin', label: 'super_admin' },
            ]}
            onChange={(v) => {
              if (v !== r) changeRole(rec, v)
            }}
          />
        ) : (
          <Tag>{r}</Tag>
        ),
    },
    {
      title: '状态',
      dataIndex: 'is_active',
      render: (v) => (v ? <Tag color="green">启用</Tag> : <Tag>停用</Tag>),
    },
    { title: '最近登录', dataIndex: 'last_login_at', render: (t) => t || '—' },
    {
      title: '操作',
      key: 'op',
      width: 280,
      render: (_, r) => {
        if (!isSuper) return '—'
        const self = isCurrentUser(r)
        return (
          <Space size={0} wrap>
            <Button type="link" onClick={() => openResetPwd(r)}>
              重置密码
            </Button>
            {r.is_active ? (
              <Button type="link" danger disabled={self} onClick={() => setActive(r, false)}>
                停用
              </Button>
            ) : (
              <Button type="link" disabled={self} onClick={() => setActive(r, true)}>
                启用
              </Button>
            )}
            <Button type="link" danger disabled={self} onClick={() => remove(r)}>
              删除
            </Button>
          </Space>
        )
      },
    },
  ]

  return (
    <div>
      {loadError && (
        <Alert type="error" message={loadError} showIcon style={{ marginBottom: 12 }} closable onClose={() => setLoadError(null)} />
      )}
      {isSuper && (
        <Button type="primary" onClick={() => setOpen(true)} style={{ marginBottom: 16 }}>
          新建账号
        </Button>
      )}
      {!isSuper && (
        <Alert type="warning" showIcon message="仅超级管理员可查看与管理账号列表。" style={{ marginBottom: 16 }} />
      )}
      <Table
        rowKey="id"
        columns={columns}
        dataSource={rows}
        pagination={false}
        loading={loading}
        locale={{ emptyText: loading ? '加载中…' : '暂无数据' }}
      />

      <Modal title="新建管理员" open={open} onOk={create} onCancel={() => setOpen(false)} destroyOnClose confirmLoading={submitting}>
        <Form form={form} layout="vertical">
          <Form.Item name="username" label="用户名" rules={[{ required: true, message: '请输入用户名' }]}>
            <Input autoComplete="off" />
          </Form.Item>
          <Form.Item name="password" label="密码" rules={passwordRules(true)}>
            <Input.Password autoComplete="new-password" />
          </Form.Item>
          <Form.Item name="role" label="角色" initialValue="reviewer">
            <Select
              options={[
                { value: 'reviewer', label: 'reviewer' },
                { value: 'super_admin', label: 'super_admin' },
              ]}
            />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={pwdTarget ? `重置密码：${pwdTarget.username}` : '重置密码'}
        open={pwdOpen}
        onOk={resetPwd}
        onCancel={() => {
          setPwdOpen(false)
          setPwdTarget(null)
        }}
        destroyOnClose
        confirmLoading={submitting}
      >
        <Form form={pwdForm} layout="vertical">
          <Form.Item name="password" label="新密码" rules={passwordRules(true)}>
            <Input.Password autoComplete="new-password" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
