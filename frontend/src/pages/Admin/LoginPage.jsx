import React, { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Card, Form, Input, Button, message } from 'antd'
import { api } from '../../utils/api'
import { useAuthStore } from '../../store/auth'

export default function LoginPage() {
  const nav = useNavigate()
  const login = useAuthStore((s) => s.login)
  const token = useAuthStore((s) => s.token)
  const [loading, setLoading] = useState(false)

  React.useEffect(() => {
    if (token) nav('/admin/dashboard', { replace: true })
  }, [token, nav])

  const onFinish = async (values) => {
    setLoading(true)
    try {
      const res = await api.post('/admin/login', values)
      const { access_token, username, role, id } = res.data
      login(access_token, username, role, id)
      message.success('登录成功')
      nav('/admin/dashboard')
    } catch (e) {
      message.error(e.response?.data?.detail || '登录失败')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div style={{ maxWidth: 400, margin: '80px auto', padding: 16 }}>
      <Card title="管理后台登录">
        <Form layout="vertical" onFinish={onFinish}>
          <Form.Item name="username" label="用户名" rules={[{ required: true }]}>
            <Input autoComplete="username" />
          </Form.Item>
          <Form.Item name="password" label="密码" rules={[{ required: true }]}>
            <Input.Password autoComplete="current-password" />
          </Form.Item>
          <Button type="primary" htmlType="submit" block loading={loading}>
            登录
          </Button>
        </Form>
      </Card>
    </div>
  )
}
