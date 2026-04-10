import React, { useEffect, useState } from 'react'
import { Card, Select, Upload, Button, Table, message, Typography } from 'antd'
import { UploadOutlined } from '@ant-design/icons'
import { api } from '../../../utils/api'

const { Paragraph } = Typography

export default function KnowledgePage() {
  const [projects, setProjects] = useState([])
  const [projectId, setProjectId] = useState()
  const [files, setFiles] = useState([])
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    api
      .get('/admin/projects')
      .then((r) => setProjects(r.data || []))
      .catch(() => message.error('加载项目失败'))
  }, [])

  const loadFiles = () => {
    if (!projectId) return
    setLoading(true)
    api
      .get(`/admin/knowledge/${projectId}`)
      .then((res) => setFiles(res.data))
      .catch((e) => message.error(e.response?.data?.detail || '加载知识库失败（需超级管理员）'))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    loadFiles()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId])

  const uploadProps = {
    multiple: true,
    showUploadList: false,
    customRequest: async ({ file, onSuccess, onError }) => {
      if (!projectId) {
        message.warning('请先选择项目')
        onError()
        return
      }
      const fd = new FormData()
      fd.append('files', file)
      try {
        await api.post(`/admin/knowledge/${projectId}/upload`, fd)
        message.success('已上传，后台索引中')
        onSuccess()
        loadFiles()
      } catch (e) {
        message.error(e.response?.data?.detail || '上传失败')
        onError(e)
      }
    },
  }

  const columns = [
    { title: '文件名', dataIndex: 'filename', key: 'filename' },
    { title: '类型', dataIndex: 'file_type', key: 'ft' },
    { title: '大小', dataIndex: 'file_size', key: 'sz' },
    { title: '分块', dataIndex: 'chunk_count', key: 'cc' },
    { title: '状态', dataIndex: 'status', key: 'st' },
    { title: '上传时间', dataIndex: 'uploaded_at', key: 'up' },
  ]

  return (
    <div>
      <Paragraph type="secondary">知识库管理（仅超级管理员）。上传后后台异步建索引。</Paragraph>
      <Card style={{ marginBottom: 16 }}>
        <Select
          style={{ width: 320, marginRight: 12 }}
          placeholder="选择项目"
          value={projectId}
          onChange={setProjectId}
          options={projects.map((p) => ({ label: p.name, value: p.id }))}
        />
        <Upload {...uploadProps}>
          <Button icon={<UploadOutlined />} disabled={!projectId}>
            上传文件
          </Button>
        </Upload>
      </Card>
      <Table rowKey="id" loading={loading} columns={columns} dataSource={files} />
    </div>
  )
}
