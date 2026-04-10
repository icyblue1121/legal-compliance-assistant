import React, { useEffect, useMemo, useState } from 'react'
import { Card, Row, Col, Statistic, Table, Typography, Spin, message, Alert, Empty } from 'antd'
import { api } from '../../../utils/api'

const { Title, Text } = Typography

function TrendBars({ data, emptyHint }) {
  const list = Array.isArray(data) ? data : []
  const max = useMemo(() => Math.max(1, ...list.map((d) => Number(d.count) || 0)), [list])
  if (list.length === 0) {
    return <Empty description={emptyHint || '暂无趋势数据'} />
  }
  return (
    <div style={{ display: 'flex', alignItems: 'flex-end', gap: 8, minHeight: 200, paddingTop: 8 }}>
      {list.map((d) => {
        const n = Number(d.count) || 0
        const h = Math.round((n / max) * 160) || (n > 0 ? 4 : 0)
        return (
          <div
            key={d.date}
            style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', minWidth: 0 }}
          >
            <Text type="secondary" style={{ fontSize: 12, marginBottom: 4 }}>
              {n}
            </Text>
            <div
              title={`${d.date}: ${n}`}
              style={{
                width: '100%',
                maxWidth: 48,
                height: h,
                background: 'linear-gradient(180deg, #1677ff 0%, #69b1ff 100%)',
                borderRadius: 4,
                transition: 'height 0.2s ease',
              }}
            />
            <Text ellipsis style={{ fontSize: 12, marginTop: 8, width: '100%', textAlign: 'center' }}>
              {d.date}
            </Text>
          </div>
        )
      })}
    </div>
  )
}

export default function Dashboard() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    setLoading(true)
    setError(null)
    api
      .get('/admin/dashboard')
      .then((res) => setData(res.data))
      .catch((e) => {
        const d = e.response?.data?.detail
        setError(typeof d === 'string' ? d : '加载仪表盘失败，请检查网络或稍后重试')
        message.error('加载仪表盘失败')
      })
      .finally(() => setLoading(false))
  }, [])

  if (loading) {
    return (
      <div style={{ textAlign: 'center', padding: 48 }}>
        <Spin size="large" tip="加载中…" />
      </div>
    )
  }

  if (error || !data) {
    return (
      <div>
        <Title level={4}>仪表盘</Title>
        <Alert type="error" showIcon message={error || '暂无数据'} style={{ marginTop: 16 }} />
      </div>
    )
  }

  const chartData = (data.trend || []).map((d) => ({ date: d.date, count: d.count }))
  const totalQueries = data.total_queries ?? 0
  const highTotal = data.high_risk_total ?? 0
  const highToday = data.high_risk_today ?? 0

  const columns = [
    { title: '项目', dataIndex: 'name', key: 'name' },
    { title: '今日', dataIndex: 'today_count', key: 'today' },
    { title: '待处理', dataIndex: 'pending_count', key: 'pending' },
    { title: '知识库', key: 'k', render: (_, r) => `${r.knowledge_indexed}/${r.knowledge_total}` },
  ]

  return (
    <div>
      <Title level={4}>仪表盘</Title>
      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} sm={12} lg={8}>
          <Card>
            <Statistic title="总查询量" value={totalQueries} />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={8}>
          <Card>
            <Statistic title="今日查询" value={data.total_today ?? 0} />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={8}>
          <Card>
            <Statistic title="待人工复核" value={data.total_pending ?? 0} />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={8}>
          <Card>
            <Statistic title="累计高风险记录" value={highTotal} valueStyle={highTotal > 0 ? { color: '#cf1322' } : undefined} />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={8}>
          <Card>
            <Statistic title="今日高风险" value={highToday} valueStyle={highToday > 0 ? { color: '#cf1322' } : undefined} />
          </Card>
        </Col>
      </Row>
      <Card title="近 7 日查询趋势" style={{ marginBottom: 16 }}>
        <TrendBars data={chartData} emptyHint="近 7 日暂无查询" />
      </Card>
      <Card title="按项目">
        {(data.projects || []).length === 0 ? (
          <Empty description="暂无项目" />
        ) : (
          <Table rowKey="id" columns={columns} dataSource={data.projects || []} pagination={false} size="small" />
        )}
      </Card>
    </div>
  )
}
