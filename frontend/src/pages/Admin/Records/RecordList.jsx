import React, { useEffect, useState } from 'react'
import { Table, Tag, Select, Button, Space, message, Popconfirm, Segmented, Typography } from 'antd'
import { useNavigate } from 'react-router-dom'
import { DeleteOutlined, ReloadOutlined } from '@ant-design/icons'
import { api } from '../../../utils/api'

function formatDateTime(value) {
  if (!value) return '-'
  try {
    return new Intl.DateTimeFormat('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    }).format(new Date(value))
  } catch {
    return '-'
  }
}

export default function RecordList() {
  const nav = useNavigate()
  const [loading, setLoading] = useState(false)
  const [data, setData] = useState({ items: [], total: 0 })
  const [page, setPage] = useState(1)
  const [filters, setFilters] = useState({ risk_level: undefined, status: undefined })
  const [view, setView] = useState('active')
  const archivedView = view === 'archived'

  const load = (p = page) => {
    setLoading(true)
    api
      .get('/admin/queries', { params: { page: p, page_size: 20, archived: archivedView, ...filters } })
      .then((res) => setData(res.data))
      .catch(() => message.error('加载记录失败'))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load(1)
    setPage(1)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filters.risk_level, filters.status, archivedView])

  useEffect(() => {
    load(page)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page])

  const deleteArchivedRecord = async (id) => {
    try {
      await api.delete(`/admin/queries/${id}`)
      message.success('已彻底删除对话')
      if (data.items.length === 1 && page > 1) {
        setPage(page - 1)
      } else {
        load(page)
      }
    } catch (e) {
      message.error(e?.response?.data?.detail || '删除失败')
    }
  }

  const columns = [
    { title: '摘要', dataIndex: 'input_summary', key: 's' },
    {
      title: '风险',
      dataIndex: 'risk_level',
      key: 'risk_level',
      render: (v) => v && <Tag>{v}</Tag>,
    },
    { title: '评分', dataIndex: 'risk_score', key: 'risk_score' },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
    },
    ...(archivedView
      ? [
          {
            title: '归档时间',
            dataIndex: 'archived_at',
            key: 'archived_at',
            render: formatDateTime,
          },
        ]
      : []),
    {
      title: '操作',
      key: 'op',
      render: (_, r) => (
        <Space>
          <Button type="link" onClick={() => nav(`/admin/records/${r.id}`)}>
            详情
          </Button>
          {archivedView && (
            <Popconfirm
              title="彻底删除这条对话？"
              description="删除后将无法恢复。"
              okText="删除"
              cancelText="取消"
              okButtonProps={{ danger: true }}
              onConfirm={() => deleteArchivedRecord(r.id)}
            >
              <Button type="link" danger icon={<DeleteOutlined />}>
                删除
              </Button>
            </Popconfirm>
          )}
        </Space>
      ),
    },
  ]

  return (
    <div>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }} wrap>
        <Space wrap>
          <Segmented
            value={view}
            onChange={setView}
            options={[
              { label: '审核记录', value: 'active' },
              { label: '已归档对话', value: 'archived' },
            ]}
          />
          <Typography.Text type="secondary">
            {archivedView ? '查看用户从前台归档的对话' : '查看当前审核记录'}
          </Typography.Text>
        </Space>
        <Button icon={<ReloadOutlined />} onClick={() => load(page)}>
          刷新
        </Button>
      </Space>

      <Space style={{ marginBottom: 16 }} wrap>
        <Select
          allowClear
          placeholder="风险等级"
          style={{ width: 120 }}
          onChange={(v) => setFilters((f) => ({ ...f, risk_level: v }))}
          options={['高', '中', '低'].map((x) => ({ label: x, value: x }))}
        />
        <Select
          allowClear
          placeholder="状态"
          style={{ width: 140 }}
          onChange={(v) => setFilters((f) => ({ ...f, status: v }))}
          options={['pending', 'reviewed', 'dismissed'].map((x) => ({ label: x, value: x }))}
        />
      </Space>
      <Table
        rowKey="id"
        loading={loading}
        columns={columns}
        dataSource={data.items}
        pagination={{
          current: page,
          pageSize: 20,
          total: data.total,
          onChange: setPage,
        }}
      />
    </div>
  )
}
