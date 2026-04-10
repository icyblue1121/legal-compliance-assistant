import React, { useCallback, useEffect, useState } from 'react'
import { Table, Button, Modal, Form, Input, InputNumber, message, Tag, Alert, Space } from 'antd'
import { api } from '../../../utils/api'
import { useAuthStore } from '../../../store/auth'
import { alertEmailsRule } from '../../../utils/formRules'

const { TextArea } = Input

export default function ProjectsPage() {
  const role = useAuthStore((s) => s.role)
  const isSuper = role === 'super_admin'
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState(null)
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [form] = Form.useForm()

  const load = useCallback(() => {
    setLoading(true)
    setLoadError(null)
    api
      .get('/admin/projects')
      .then((res) => setRows(Array.isArray(res.data) ? res.data : []))
      .catch((e) => {
        const d = e.response?.data?.detail
        setLoadError(typeof d === 'string' ? d : '加载项目失败')
        message.error(typeof d === 'string' ? d : '加载项目失败')
      })
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const openCreate = () => {
    setEditing(null)
    form.resetFields()
    form.setFieldsValue({ risk_threshold: 75 })
    setOpen(true)
  }

  const openEdit = (r) => {
    setEditing(r)
    form.setFieldsValue({
      name: r.name,
      description: r.description,
      risk_threshold: r.risk_threshold ?? 75,
      risk_keywords: (r.risk_keywords || []).join('\n'),
      alert_emails: (r.alert_emails || []).join(','),
    })
    setOpen(true)
  }

  const submit = async () => {
    try {
      const v = await form.validateFields()
      setSubmitting(true)
      const payload = {
        name: v.name,
        description: v.description,
        risk_threshold: v.risk_threshold,
        risk_keywords: v.risk_keywords
          ? String(v.risk_keywords)
              .split(/\n|,/)
              .map((s) => s.trim())
              .filter(Boolean)
          : [],
        alert_emails: v.alert_emails
          ? String(v.alert_emails)
              .split(/[,;]/)
              .map((s) => s.trim())
              .filter(Boolean)
          : [],
      }
      if (editing) {
        await api.put(`/admin/projects/${editing.id}`, payload)
        message.success('已更新')
      } else {
        await api.post('/admin/projects', payload)
        message.success('已创建')
      }
      setOpen(false)
      load()
    } catch (e) {
      if (e?.errorFields) return
      message.error(e.response?.data?.detail || '操作失败')
    } finally {
      setSubmitting(false)
    }
  }

  const archive = (r) => {
    Modal.confirm({
      title: `归档项目「${r.name}」？`,
      content: '归档后列表中将不再展示，相关数据仍保留在库中。',
      okText: '归档',
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.delete(`/admin/projects/${r.id}`)
          message.success('已归档')
          load()
        } catch (e) {
          message.error(e.response?.data?.detail || '归档失败')
          throw e
        }
      },
    })
  }

  const columns = [
    { title: '名称', dataIndex: 'name', ellipsis: true },
    { title: '风险阈值', dataIndex: 'risk_threshold', width: 100 },
    {
      title: '告警邮箱',
      dataIndex: 'alert_emails',
      render: (em) =>
        (em || []).length ? (
          <span>
            {(em || []).map((x) => (
              <Tag key={x}>{x}</Tag>
            ))}
          </span>
        ) : (
          '—'
        ),
    },
    {
      title: '操作',
      key: 'op',
      width: 160,
      render: (_, r) =>
        isSuper ? (
          <Space size={0}>
            <Button type="link" onClick={() => openEdit(r)}>
              编辑
            </Button>
            <Button type="link" danger onClick={() => archive(r)}>
              归档
            </Button>
          </Space>
        ) : (
          '—'
        ),
    },
  ]

  return (
    <div>
      {loadError && (
        <Alert type="error" message={loadError} showIcon style={{ marginBottom: 12 }} closable onClose={() => setLoadError(null)} />
      )}
      {isSuper && (
        <Button type="primary" onClick={openCreate} style={{ marginBottom: 16 }}>
          新建项目
        </Button>
      )}
      {!isSuper && (
        <Alert
          type="info"
          showIcon
          message="仅超级管理员可创建、编辑或归档项目。"
          style={{ marginBottom: 16 }}
        />
      )}
      <Table
        rowKey="id"
        columns={columns}
        dataSource={rows}
        pagination={false}
        loading={loading}
        locale={{ emptyText: loading ? '加载中…' : '暂无项目' }}
      />
      <Modal
        title={editing ? '编辑项目' : '新建项目'}
        open={open}
        onOk={submit}
        onCancel={() => setOpen(false)}
        width={640}
        destroyOnClose
        confirmLoading={submitting}
        okButtonProps={{ disabled: !isSuper }}
      >
        <Form form={form} layout="vertical" disabled={!isSuper}>
          <Form.Item name="name" label="项目名称" rules={[{ required: true, message: '请输入项目名称' }]}>
            <Input placeholder="唯一名称" />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <TextArea rows={2} placeholder="可选" />
          </Form.Item>
          <Form.Item
            name="risk_threshold"
            label="风险阈值（0–100）"
            rules={[{ required: true, message: '请填写风险阈值' }]}
            initialValue={75}
          >
            <InputNumber min={0} max={100} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="risk_keywords" label="项目关键词（每行一个，可选）">
            <TextArea rows={4} placeholder="每行一个关键词" />
          </Form.Item>
          <Form.Item name="alert_emails" label="告警邮箱（逗号或分号分隔）" rules={[alertEmailsRule()]}>
            <Input placeholder="a@x.com,b@y.com" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
