import React from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'
import QueryPage from './pages/Query/QueryPage'
import LoginPage from './pages/Admin/LoginPage'
import AdminLayout from './pages/Admin/AdminLayout'
import Dashboard from './pages/Admin/Dashboard/Dashboard'
import RecordList from './pages/Admin/Records/RecordList'
import RecordDetail from './pages/Admin/Records/RecordDetail'
import KnowledgePage from './pages/Admin/Knowledge/KnowledgePage'
import ConfigPage from './pages/Admin/Config/ConfigPage'
import AccountsPage from './pages/Admin/Accounts/AccountsPage'
import ProjectsPage from './pages/Admin/Projects/ProjectsPage'
import KeywordsPage from './pages/Admin/Keywords/KeywordsPage'
import { useAuthStore } from './store/auth'

function RequireAuth({ children }) {
  const token = useAuthStore((s) => s.token)
  if (!token) return <Navigate to="/admin/login" replace />
  return children
}

export default function App() {
  return (
    <Routes>
      {/* 前台：免登录 */}
      <Route path="/" element={<QueryPage />} />

      {/* 后台登录 */}
      <Route path="/admin/login" element={<LoginPage />} />

      {/* 后台管理（需登录） */}
      <Route path="/admin" element={<RequireAuth><AdminLayout /></RequireAuth>}>
        <Route index element={<Navigate to="/admin/dashboard" replace />} />
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="records" element={<RecordList />} />
        <Route path="records/:id" element={<RecordDetail />} />
        <Route path="knowledge" element={<KnowledgePage />} />
        <Route path="config" element={<ConfigPage />} />
        <Route path="accounts" element={<AccountsPage />} />
        <Route path="projects" element={<ProjectsPage />} />
        <Route path="keywords" element={<KeywordsPage />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
