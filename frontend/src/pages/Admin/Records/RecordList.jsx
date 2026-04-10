import React, { useEffect, useState } from 'react'
import { Table, Tag, Select, Button, Space, message } from 'antd'
import { useNavigate } from 'react-router-dom'
import { api } from '../../../utils/api'

export default function RecordList() {
  const nav = useNavigate()
  const [loading, setLoading] = useState(false)
  const [data, setData] = useState({ items: [], total: 0 })
  const [page, setPage] = useState(1)
  const [filters, setFilters] = useState({ risk_level: undefined, status: undefined })

  const load = (p = page) => {
    setLoading(true)
    api
      .get('/admin/queries', { params: { page: p, page_size: 20, ...filters } })
      .then((res) => setData(res.data))
      .catch(() => message.error('加载记录失败'))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load(1)
    setPage(1)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filters.risk_level, filters.status])

  useEffect(() => {
    load(page)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page])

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
    {
      title: '操作',
      key: 'op',
      render: (_, r) => (
        <Button type="link" onClick={() => nav(`/admin/records/${r.id}`)}>
          详情
        </Button>
      ),
    },
  ]

  return (
    <div>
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
        <Button onClick={() => load(page)}>刷新</Button>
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
