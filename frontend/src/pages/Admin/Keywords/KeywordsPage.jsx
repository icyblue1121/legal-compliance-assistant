import React, { useCallback, useEffect, useState } from 'react'
import { Table, Button, Modal, Form, Input, message, Select, Alert, Space } from 'antd'
import { useAuthStore } from '../../../store/auth'
import { api } from '../../../utils/api'

const CATEGORY_PRESETS = [
  { value: '', label: '全部分类' },
  { value: '极限词', label: '极限词' },
  { value: '违禁词', label: '违禁词' },
  { value: '敏感词', label: '敏感词' },
]

export default function KeywordsPage() {
  const role = useAuthStore((s) => s.role)
  const isSuper = role === 'super_admin'
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState(null)
  const [categoryFilter, setCategoryFilter] = useState('')
  const [open, setOpen] = useState(false)
  const [editOpen, setEditOpen] = useState(false)
  const [batchOpen, setBatchOpen] = useState(false)
  const [editing, setEditing] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [form] = Form.useForm()
  const [editForm] = Form.useForm()
  const [batchForm] = Form.useForm()

  const load = useCallback(() => {
    setLoading(true)
    setLoadError(null)
    const params = {}
    if (categoryFilter) params.category = categoryFilter
    api
      .get('/admin/keywords', { params })
      .then((res) => setRows(Array.isArray(res.data) ? res.data : []))
      .catch((e) => {
        const d = e.response?.data?.detail
        setLoadError(typeof d === 'string' ? d : '加载关键词失败')
        message.error(typeof d === 'string' ? d : '加载关键词失败')
      })
      .finally(() => setLoading(false))
  }, [categoryFilter])

  useEffect(() => {
    load()
  }, [load])

  const del = (r) => {
    Modal.confirm({
      title: `删除关键词「${r.keyword}」？`,
      okText: '删除',
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.delete(`/admin/keywords/${r.id}`)
          message.success('已删除')
          load()
        } catch (e) {
          message.error(e.response?.data?.detail || '删除失败')
          throw e
        }
      },
    })
  }

  const create = async () => {
    try {
      const v = await form.validateFields()
      setSubmitting(true)
      await api.post('/admin/keywords', v)
      message.success('已添加')
      setOpen(false)
      form.resetFields()
      load()
    } catch (e) {
      if (e?.errorFields) return
      message.error(e.response?.data?.detail || '添加失败')
    } finally {
      setSubmitting(false)
    }
  }

  const openEdit = (r) => {
    setEditing(r)
    editForm.setFieldsValue({ keyword: r.keyword, category: r.category || undefined })
    setEditOpen(true)
  }

  const saveEdit = async () => {
    if (!editing) return
    try {
      const v = await editForm.validateFields()
      setSubmitting(true)
      await api.put(`/admin/keywords/${editing.id}`, v)
      message.success('已保存')
      setEditOpen(false)
      setEditing(null)
      load()
    } catch (e) {
      if (e?.errorFields) return
      message.error(e.response?.data?.detail || '保存失败')
    } finally {
      setSubmitting(false)
    }
  }

  const submitBatch = async () => {
    try {
      const v = await batchForm.validateFields()
      const lines = String(v.lines || '')
        .split(/\n/)
        .map((s) => s.trim())
        .filter(Boolean)
      if (!lines.length) {
        message.warning('请输入至少一行关键词')
        return
      }
      setSubmitting(true)
      const items = lines.map((keyword) => ({ keyword, category: v.batch_category || null }))
      const res = await api.post('/admin/keywords/batch', { items })
      const { created = 0, skipped = 0, errors = [] } = res.data || {}
      message.success(`导入完成：新增 ${created}，跳过 ${skipped}`)
      if (errors.length) {
        Modal.info({ title: '部分跳过', content: errors.join('\n') })
      }
      setBatchOpen(false)
      batchForm.resetFields()
      load()
    } catch (e) {
      if (e?.errorFields) return
      message.error(e.response?.data?.detail || '批量导入失败')
    } finally {
      setSubmitting(false)
    }
  }

  const columns = [
    { title: 'ID', dataIndex: 'id', width: 70 },
    { title: '关键词', dataIndex: 'keyword', ellipsis: true },
    { title: '分类', dataIndex: 'category', render: (c) => c || '—' },
    {
      title: '操作',
      key: 'op',
      width: isSuper ? 160 : 60,
      render: (_, r) =>
        isSuper ? (
          <Space size={0}>
            <Button type="link" onClick={() => openEdit(r)}>
              编辑
            </Button>
            <Button type="link" danger onClick={() => del(r)}>
              删除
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
      <Space wrap style={{ marginBottom: 16 }}>
        <span>分类筛选：</span>
        <Select
          style={{ width: 160 }}
          value={categoryFilter}
          onChange={(v) => setCategoryFilter(v)}
          options={CATEGORY_PRESETS}
        />
        <Button onClick={() => load()} loading={loading}>
          刷新
        </Button>
        {isSuper && (
          <>
            <Button type="primary" onClick={() => setOpen(true)}>
              添加关键词
            </Button>
            <Button onClick={() => setBatchOpen(true)}>批量导入</Button>
          </>
        )}
      </Space>
      {!isSuper && (
        <Alert type="info" showIcon message="仅超级管理员可维护全局关键词。" style={{ marginBottom: 16 }} />
      )}
      <p style={{ color: 'rgba(0,0,0,0.45)', marginBottom: 12 }}>
        全局关键词与项目无关；后端模型含「关键词、分类」字段。风险等级请用分类维度区分（如敏感词/违禁词）。
      </p>
      <Table
        rowKey="id"
        columns={columns}
        dataSource={rows}
        pagination={false}
        loading={loading}
        locale={{ emptyText: loading ? '加载中…' : '暂无关键词' }}
      />

      <Modal title="添加全局关键词" open={open} onOk={create} onCancel={() => setOpen(false)} destroyOnClose confirmLoading={submitting}>
        <Form form={form} layout="vertical">
          <Form.Item name="keyword" label="关键词" rules={[{ required: true, message: '请输入关键词' }]}>
            <Input placeholder="全局唯一" />
          </Form.Item>
          <Form.Item name="category" label="分类">
            <Select allowClear placeholder="可选" options={CATEGORY_PRESETS.filter((x) => x.value)} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="编辑关键词"
        open={editOpen}
        onOk={saveEdit}
        onCancel={() => {
          setEditOpen(false)
          setEditing(null)
        }}
        destroyOnClose
        confirmLoading={submitting}
      >
        <Form form={editForm} layout="vertical">
          <Form.Item name="keyword" label="关键词" rules={[{ required: true, message: '请输入关键词' }]}>
            <Input />
          </Form.Item>
          <Form.Item name="category" label="分类">
            <Select allowClear placeholder="可选" options={CATEGORY_PRESETS.filter((x) => x.value)} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="批量导入关键词"
        open={batchOpen}
        onOk={submitBatch}
        onCancel={() => setBatchOpen(false)}
        destroyOnClose
        width={560}
        confirmLoading={submitting}
      >
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message="每行一个关键词；将调用 /admin/keywords/batch。已存在的词会跳过。"
        />
        <Form form={batchForm} layout="vertical">
          <Form.Item name="batch_category" label="统一分类（可选）">
            <Select allowClear placeholder="不选则导入为无分类" options={CATEGORY_PRESETS.filter((x) => x.value)} />
          </Form.Item>
          <Form.Item
            name="lines"
            label="关键词列表"
            rules={[{ required: true, message: '请输入关键词' }]}
          >
            <Input.TextArea rows={10} placeholder={'每行一个关键词\n例如：\n虚假宣传\n绝对化用语'} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
