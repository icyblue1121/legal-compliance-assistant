import React, { useMemo } from 'react'
import { Outlet, useNavigate, useLocation } from 'react-router-dom'
import { Layout, Menu, Button, Typography, Space } from 'antd'
import {
  DashboardOutlined,
  UnorderedListOutlined,
  BookOutlined,
  SettingOutlined,
  TeamOutlined,
  ProjectOutlined,
  TagsOutlined,
  LogoutOutlined,
} from '@ant-design/icons'
import { useAuthStore } from '../../store/auth'

const { Header, Sider, Content } = Layout

export default function AdminLayout() {
  const nav = useNavigate()
  const loc = useLocation()
  const { username, role, logout } = useAuthStore()

  const items = useMemo(() => {
    const base = [
      { key: '/admin/dashboard', icon: <DashboardOutlined />, label: '仪表盘' },
      { key: '/admin/records', icon: <UnorderedListOutlined />, label: '审核记录' },
    ]
    const superOnly = [
      { key: '/admin/knowledge', icon: <BookOutlined />, label: '知识库' },
      { key: '/admin/config', icon: <SettingOutlined />, label: '系统配置' },
      { key: '/admin/accounts', icon: <TeamOutlined />, label: '账号管理' },
      { key: '/admin/projects', icon: <ProjectOutlined />, label: '项目管理' },
      { key: '/admin/keywords', icon: <TagsOutlined />, label: '全局关键词' },
    ]
    return role === 'super_admin' ? [...base, ...superOnly] : [...base, { key: '/admin/keywords', icon: <TagsOutlined />, label: '全局关键词' }]
  }, [role])

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider breakpoint="lg" collapsedWidth={0}>
        <div style={{ color: '#fff', padding: 16, fontWeight: 600 }}>合规助手</div>
        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={[loc.pathname.startsWith('/admin/records/') ? '/admin/records' : loc.pathname]}
          items={items}
          onClick={({ key }) => nav(key)}
        />
      </Sider>
      <Layout>
        <Header style={{ background: '#fff', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <Typography.Text type="secondary">管理后台</Typography.Text>
          <Space>
            <Typography.Text>{username}</Typography.Text>
            <Typography.Text type="secondary">({role})</Typography.Text>
            <Button
              icon={<LogoutOutlined />}
              onClick={() => {
                logout()
                nav('/admin/login')
              }}
            >
              退出
            </Button>
          </Space>
        </Header>
        <Content style={{ margin: 16 }}>
          <div style={{ background: '#fff', padding: 16, minHeight: 360 }}>
            <Outlet />
          </div>
        </Content>
      </Layout>
    </Layout>
  )
}
