import React, { useEffect, useMemo, useState } from 'react'
import { useParams } from 'react-router-dom'
import {
  Typography,
  Descriptions,
  Card,
  Button,
  Space,
  Input,
  message,
  Tag,
  List,
  Alert,
  Table,
  Image,
} from 'antd'
import { DownloadOutlined, FileOutlined, WarningOutlined } from '@ant-design/icons'
import { api } from '../../../utils/api'

const { Title, Paragraph, Text } = Typography

function basename(p) {
  if (!p) return ''
  const parts = p.split(/[/\\]/)
  return parts[parts.length - 1] || p
}

function AuthImage({ recordId, name }) {
  const [src, setSrc] = useState(null)
  useEffect(() => {
    let objectUrl
    let cancelled = false
    api
      .get(`/admin/queries/${recordId}/attachments/${encodeURIComponent(name)}`, { responseType: 'blob' })
      .then((res) => {
        if (cancelled) return
        objectUrl = window.URL.createObjectURL(res.data)
        setSrc(objectUrl)
      })
      .catch(() => {})
    return () => {
      cancelled = true
      if (objectUrl) window.URL.revokeObjectURL(objectUrl)
    }
  }, [recordId, name])
  if (!src) return <Text type="secondary">加载中…</Text>
  return <Image src={src} width={120} style={{ borderRadius: 4 }} />
}

function isHighRisk(level) {
  const s = String(level || '')
  return s === '高' || s.toUpperCase() === 'HIGH'
}

function DividerPlain() {
  return <div style={{ height: 1, background: '#f0f0f0', margin: '16px 0' }} />
}

function imageReviewStatus(item) {
  const status = item?.review_status
  if (status === 'processed') return { text: '已送入视觉审核', color: 'green' }
  if (status === 'not_processed') return { text: '未视觉读取', color: 'orange' }
  if (status === 'selected') return { text: '已选中', color: 'blue' }
  if (status === 'skipped') return { text: '未审核', color: 'default' }
  return { text: item?.selected_for_review ? '已选中' : '未审核', color: 'default' }
}

function imageReviewSource(item) {
  if (item?.source === 'webpage') return '网页图片'
  if (item?.source === 'upload') return '上传图片'
  return item?.source || '图片'
}

export default function RecordDetail() {
  const { id } = useParams()
  const [row, setRow] = useState(null)
  const [note, setNote] = useState('')
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState(null)

  const attachmentRows = useMemo(() => {
    if (!row) return []
    const paths = Array.isArray(row.file_paths) ? row.file_paths : []
    // Screenshots live under .../screenshots/ and are shown in the evidence table
    // as thumbnails, not in the user-attachment list.
    return paths
      .filter((p) => !String(p).includes('/screenshots/'))
      .map((p, i) => ({
        key: String(i),
        name: basename(p),
        path: p,
      }))
  }, [row])

  const load = () => {
    setLoading(true)
    setLoadError(null)
    api
      .get(`/admin/queries/${id}`)
      .then((res) => setRow(res.data))
      .catch((e) => {
        const d = e.response?.data?.detail
        setLoadError(typeof d === 'string' ? d : '加载失败')
        message.error('加载失败')
      })
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id])

  const addNote = async () => {
    if (!note.trim()) return
    try {
      await api.post(`/admin/queries/${id}/notes`, { content: note.trim() })
      setNote('')
      message.success('已添加备注')
      load()
    } catch (e) {
      message.error(e.response?.data?.detail || '失败')
    }
  }

  const setStatus = async (status) => {
    try {
      await api.put(`/admin/queries/${id}/status`, { status })
      message.success('已更新状态')
      load()
    } catch (e) {
      message.error(e.response?.data?.detail || '失败')
    }
  }

  const downloadFile = async (path) => {
    const name = basename(path)
    try {
      const res = await api.get(`/admin/queries/${id}/attachments/${encodeURIComponent(name)}`, {
        responseType: 'blob',
      })
      const url = window.URL.createObjectURL(res.data)
      const a = document.createElement('a')
      a.href = url
      a.download = name
      a.click()
      window.URL.revokeObjectURL(url)
    } catch {
      message.error('下载失败')
    }
  }

  if (loading) return <Paragraph>加载中…</Paragraph>
  if (loadError) {
    return (
      <div>
        <Title level={4}>审核详情</Title>
        <Alert type="error" showIcon message={loadError} style={{ marginTop: 16 }} />
      </div>
    )
  }
  if (!row) return <Paragraph>未找到记录</Paragraph>

  const ai = row.ai_response && typeof row.ai_response === 'object' ? row.ai_response : {}
  const violations = Array.isArray(ai.violations) ? ai.violations : []
  const suggestions = Array.isArray(ai.suggestions) ? ai.suggestions : []
  const summary = ai.summary != null ? String(ai.summary) : ''
  const ragSources = Array.isArray(ai.rag_sources) ? ai.rag_sources : []
  const high = isHighRisk(row.risk_level)
  const keywords = Array.isArray(row.triggered_keywords) ? row.triggered_keywords : []
  const imageReviewRows = Array.isArray(ai.image_reviews)
    ? ai.image_reviews.map((item, i) => ({ ...item, key: String(i) }))
    : []

  return (
    <div>
      <Title level={4}>审核详情</Title>
      <Descriptions bordered size="small" column={1} style={{ marginBottom: 16 }}>
        <Descriptions.Item label="记录 ID">{row.id}</Descriptions.Item>
        <Descriptions.Item label="项目 ID">{row.project_id ?? '—'}</Descriptions.Item>
        <Descriptions.Item label="状态">{row.status ?? '—'}</Descriptions.Item>
        <Descriptions.Item label="创建时间">{row.created_at ?? '—'}</Descriptions.Item>
      </Descriptions>

      <Card title="输入摘要 / 文本" style={{ marginBottom: 16 }}>
        <Paragraph style={{ whiteSpace: 'pre-wrap' }}>{row.input_text || '（无文本）'}</Paragraph>
      </Card>

      <Card
        title={
          <Space>
            <FileOutlined />
            <span>附件</span>
          </Space>
        }
        style={{ marginBottom: 16 }}
      >
        {attachmentRows.length === 0 ? (
          <Text type="secondary">无附件</Text>
        ) : (
          <Table
            size="small"
            pagination={false}
            rowKey="key"
            dataSource={attachmentRows}
            columns={[
              {
                title: '文件名',
                dataIndex: 'name',
                key: 'name',
                render: (name) => (
                  <Space>
                    <FileOutlined />
                    <Text ellipsis={{ tooltip: name }} style={{ maxWidth: 360 }}>
                      {name}
                    </Text>
                  </Space>
                ),
              },
              {
                title: '操作',
                key: 'act',
                width: 120,
                render: (_, r) => (
                  <Button type="primary" size="small" icon={<DownloadOutlined />} onClick={() => downloadFile(r.path)}>
                    下载
                  </Button>
                ),
              },
            ]}
          />
        )}
      </Card>

      <Card title="图片审核" style={{ marginBottom: 16 }}>
        {imageReviewRows.length === 0 ? (
          <Text type="secondary">无图片审核记录</Text>
        ) : (
          <Table
            size="small"
            pagination={false}
            rowKey="key"
            dataSource={imageReviewRows}
            columns={[
              {
                title: '状态',
                key: 'status',
                width: 140,
                render: (_, item) => {
                  const status = imageReviewStatus(item)
                  return <Tag color={status.color}>{status.text}</Tag>
                },
              },
              {
                title: '来源',
                key: 'source',
                width: 100,
                render: (_, item) => imageReviewSource(item),
              },
              {
                title: '图片',
                key: 'image',
                render: (_, item) => {
                  if (item.download_name) {
                    return <AuthImage recordId={id} name={item.download_name} />
                  }
                  const label = item.filename || item.url || basename(item.path)
                  if (item.url) {
                    return (
                      <Typography.Link href={item.url} target="_blank" rel="noreferrer">
                        {label}
                      </Typography.Link>
                    )
                  }
                  return <Text ellipsis={{ tooltip: label }}>{label || '—'}</Text>
                },
              },
              {
                title: '格式/尺寸',
                key: 'meta',
                width: 150,
                render: (_, item) => {
                  const size = item.width && item.height ? `${item.width}x${item.height}` : ''
                  return [item.media_type, size].filter(Boolean).join(' / ') || '—'
                },
              },
              {
                title: '说明',
                key: 'note',
                render: (_, item) => (
                  <div>
                    {item.reason ? <div>{item.reason}</div> : null}
                    {item.note ? <Text type="secondary">{item.note}</Text> : null}
                  </div>
                ),
              },
            ]}
          />
        )}
      </Card>

      <Card
        title="风险与命中"
        style={{ marginBottom: 16, borderColor: high ? '#ffa39e' : undefined }}
      >
        {high && (
          <Alert
            type="error"
            showIcon
            icon={<WarningOutlined />}
            message="高风险"
            style={{ marginBottom: 12 }}
          />
        )}
        <Space wrap style={{ marginBottom: 12 }}>
          <Text>风险等级：</Text>
          <Tag color={high ? 'red' : row.risk_level === '中' ? 'orange' : 'default'}>{row.risk_level ?? '—'}</Tag>
          <Text>评分：</Text>
          <Tag>{row.risk_score != null ? row.risk_score : '—'}</Tag>
          <Text>关键词命中：</Text>
          <Tag color={row.keyword_triggered ? 'orange' : 'default'}>{row.keyword_triggered ? '是' : '否'}</Tag>
        </Space>
        {keywords.length > 0 && (
          <>
            <Text strong>命中关键词</Text>
            <div style={{ marginTop: 8 }}>
              <Space wrap>
                {keywords.map((k) => (
                  <Tag key={k} color="orange">
                    {k}
                  </Tag>
                ))}
              </Space>
            </div>
          </>
        )}
        {summary ? (
          <>
            <DividerPlain />
            <Text strong>AI 摘要</Text>
            <Paragraph style={{ marginTop: 8 }}>{summary}</Paragraph>
          </>
        ) : null}
        {violations.length > 0 && (
          <>
            <DividerPlain />
            <Text strong>违规点</Text>
            <List
              style={{ marginTop: 8 }}
              size="small"
              dataSource={violations}
              renderItem={(item) => (
                <List.Item>
                  <div>
                    <Text strong>{item?.description || '（无描述）'}</Text>
                    <div>
                      <Text type="secondary">{item?.law_ref || '—'}</Text>
                      {item?.severity ? <Tag style={{ marginLeft: 8 }}>{item.severity}</Tag> : null}
                    </div>
                  </div>
                </List.Item>
              )}
            />
          </>
        )}
        {ragSources.length > 0 && (
          <>
            <DividerPlain />
            <Text strong>知识库参考</Text>
            <List style={{ marginTop: 8 }} size="small" dataSource={ragSources} renderItem={(t) => <List.Item>{t}</List.Item>} />
          </>
        )}
      </Card>

      <Card title="修改建议" style={{ marginBottom: 16 }}>
        {suggestions.length === 0 ? (
          <Text type="secondary">暂无建议</Text>
        ) : (
          <List size="small" dataSource={suggestions} renderItem={(t) => <List.Item>{t}</List.Item>} />
        )}
      </Card>

      <Card title="人工备注" style={{ marginBottom: 16 }}>
        <List
          dataSource={Array.isArray(row.human_notes) ? row.human_notes : []}
          locale={{ emptyText: '暂无备注' }}
          renderItem={(n) => (
            <List.Item>
              <div>
                <Tag>{n?.author ?? '—'}</Tag> {n?.created_at ?? ''}
                <div>{n?.content ?? ''}</div>
              </div>
            </List.Item>
          )}
        />
        <Space.Compact style={{ width: '100%', marginTop: 8 }}>
          <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="添加备注" />
          <Button type="primary" onClick={addNote}>
            添加
          </Button>
        </Space.Compact>
      </Card>

      <Space wrap>
        <Button onClick={() => setStatus('reviewed')}>标为已审核</Button>
        <Button onClick={() => setStatus('dismissed')}>标为忽略</Button>
        <Button onClick={() => setStatus('pending')}>恢复待处理</Button>
      </Space>
    </div>
  )
}
