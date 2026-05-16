import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Alert,
  Button,
  Empty,
  Form,
  Input,
  List,
  Popconfirm,
  Select,
  Space,
  Tag,
  Tooltip,
  Typography,
  Upload,
  message,
} from 'antd'
import {
  AppstoreOutlined,
  AuditOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
  ExclamationCircleOutlined,
  FileSearchOutlined,
  FileTextOutlined,
  HistoryOutlined,
  InboxOutlined,
  LinkOutlined,
  PlusOutlined,
  SafetyCertificateOutlined,
  SendOutlined,
  WarningOutlined,
} from '@ant-design/icons'
import { api } from '../../utils/api'
import { countSelectedImageFiles } from '../../utils/queryUpload'
import './QueryPage.css'

const { Paragraph, Text, Title } = Typography
const { Dragger } = Upload
const HISTORY_STORAGE_KEY = 'legal-compliance-query-conversations-v1'
const MAX_FILE_SIZE_MB = 10
const MAX_FILE_SIZE = MAX_FILE_SIZE_MB * 1024 * 1024
const HISTORY_TITLE_MAX_LENGTH = 48
const HISTORY_PREVIEW_MAX_LENGTH = 88
const DEFAULT_COLUMN_RATIOS = [2, 3, 5]
const MIN_COLUMN_WIDTHS = [220, 280, 420]
const COLUMN_RESIZER_WIDTH = 10
const KEYBOARD_RESIZE_STEP = 24

function formatRequestError(err) {
  const d = err?.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) {
    return d
      .map((x) => (typeof x === 'object' && x?.msg ? x.msg : String(x)))
      .filter(Boolean)
      .join('；') || '请求失败'
  }
  if (d && typeof d === 'object' && d.message) return String(d.message)
  return err?.message || '提交失败，请稍后重试'
}

function isHighRisk(result) {
  if (!result) return false
  const code = String(result.risk_level_code || '').toUpperCase()
  if (code === 'HIGH') return true
  const lv = String(result.risk_level || '')
  return lv === '高' || lv.toUpperCase() === 'HIGH'
}

function readStoredConversations() {
  try {
    const raw = window.localStorage.getItem(HISTORY_STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed.map(normalizeStoredConversation).filter(Boolean) : []
  } catch {
    return []
  }
}

function createConversationId() {
  return `conversation-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function compactText(value, fallback = '新合规审核', maxLength = 32) {
  const normalized = String(value || '')
    .replace(/\s+/g, ' ')
    .trim()
  if (!normalized) return fallback
  return normalized.length > maxLength ? `${normalized.slice(0, maxLength)}...` : normalized
}

function formatConversationTime(value) {
  if (!value) return ''
  try {
    return new Intl.DateTimeFormat('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    }).format(new Date(value))
  } catch {
    return ''
  }
}

function getRiskColor(result) {
  if (!result) return 'default'
  if (isHighRisk(result)) return 'red'
  if (result.risk_level === '中' || String(result.risk_level_code || '').toUpperCase() === 'MEDIUM') return 'orange'
  if (result.risk_level || result.risk_level_code) return 'green'
  return 'default'
}

function getRiskTone(result) {
  if (!result) return 'pending'
  if (isHighRisk(result)) return 'high'
  if (result.risk_level === '中' || String(result.risk_level_code || '').toUpperCase() === 'MEDIUM') return 'medium'
  if (result.risk_level || result.risk_level_code) return 'low'
  return 'pending'
}

function getRiskLabel(result) {
  if (!result) return '待审核'
  return result.risk_level || result.risk_level_code || '已完成'
}

function getFileNames(fileList) {
  return fileList.map((f) => f.name).filter(Boolean)
}

function getDefaultColumnWidths(containerWidth) {
  const availableWidth = Math.max(0, containerWidth - COLUMN_RESIZER_WIDTH * 2)
  const ratioTotal = DEFAULT_COLUMN_RATIOS.reduce((sum, value) => sum + value, 0)
  return DEFAULT_COLUMN_RATIOS.map((ratio) => (availableWidth * ratio) / ratioTotal)
}

function resizeColumnPair(widths, dividerIndex, delta) {
  const next = [...widths]
  const leftIndex = dividerIndex
  const rightIndex = dividerIndex + 1
  const minLeft = MIN_COLUMN_WIDTHS[leftIndex]
  const minRight = MIN_COLUMN_WIDTHS[rightIndex]
  const clampedDelta = Math.max(minLeft - next[leftIndex], Math.min(delta, next[rightIndex] - minRight))

  next[leftIndex] += clampedDelta
  next[rightIndex] -= clampedDelta

  return next
}

function fitColumnWidths(widths, containerWidth) {
  const availableWidth = Math.max(0, containerWidth - COLUMN_RESIZER_WIDTH * 2)
  const minTotal = MIN_COLUMN_WIDTHS.reduce((sum, value) => sum + value, 0)
  if (!availableWidth || availableWidth < minTotal) return null

  const currentTotal = widths.reduce((sum, value) => sum + value, 0)
  if (!currentTotal) return getDefaultColumnWidths(containerWidth)

  const scaled = widths.map((value) => (value / currentTotal) * availableWidth)
  let next = scaled.map((value, index) => Math.max(value, MIN_COLUMN_WIDTHS[index]))
  let overflow = next.reduce((sum, value) => sum + value, 0) - availableWidth

  while (overflow > 0.5) {
    const shrinkable = next
      .map((value, index) => ({ index, room: value - MIN_COLUMN_WIDTHS[index] }))
      .filter((item) => item.room > 0.5)
    const roomTotal = shrinkable.reduce((sum, item) => sum + item.room, 0)
    if (!roomTotal) break
    shrinkable.forEach((item) => {
      const shrink = Math.min(item.room, (overflow * item.room) / roomTotal)
      next[item.index] -= shrink
    })
    overflow = next.reduce((sum, value) => sum + value, 0) - availableWidth
  }

  return next
}

function buildInputSummary({ textValue, urlValue, fileNames }) {
  if (textValue) return compactText(`文本：${textValue}`, '文本审核', HISTORY_PREVIEW_MAX_LENGTH)
  if (urlValue) return compactText(`网页：${urlValue}`, '网页审核', HISTORY_PREVIEW_MAX_LENGTH)
  if (fileNames.length > 0) return compactText(`附件：${fileNames.join('、')}`, '附件审核', HISTORY_PREVIEW_MAX_LENGTH)
  return '新合规审核'
}

function getUrlLabel(urlValue) {
  const raw = String(urlValue || '').trim()
  if (!raw) return ''
  try {
    const parsed = new URL(raw)
    const host = parsed.hostname.replace(/^www\./, '')
    const path = parsed.pathname.replace(/\/+$/, '')
    const concisePath = path && path !== '/' ? path.split('/').filter(Boolean).slice(0, 2).join('/') : ''
    return concisePath ? `${host}/${concisePath}` : host
  } catch {
    return compactText(raw, '', 34)
  }
}

function getTextSubject(textValue) {
  const normalized = String(textValue || '')
    .replace(/\s+/g, ' ')
    .trim()
  if (!normalized) return ''

  const activityMatch = normalized.match(/[^。！？!?；;]{0,18}(活动|促销|推广|广告|页面|专题|落地页|报名|抽奖|优惠|赛事|发布会)[^。！？!?；;]{0,26}/)
  return compactText(activityMatch?.[0] || normalized, '文本内容', 34)
}

function getAuditSubject({ textValue, urlValue, fileNames }) {
  if (urlValue) return `网站审核：${getUrlLabel(urlValue)}`
  if (textValue) return `活动/文案审核：${getTextSubject(textValue)}`
  if (fileNames.length > 0) {
    const firstFile = compactText(fileNames[0], '附件', 24)
    return fileNames.length > 1 ? `附件审核：${firstFile} 等${fileNames.length}个文件` : `附件审核：${firstFile}`
  }
  return '新合规审核'
}

function getResultKeywords(result) {
  const explicit = Array.isArray(result?.triggered_keywords) ? result.triggered_keywords : []
  const violationRefs = Array.isArray(result?.hit_clauses) ? result.hit_clauses : []
  return [...explicit, ...violationRefs]
    .map((item) => String(item || '').trim())
    .filter(Boolean)
    .slice(0, 2)
}

function buildConversationTitle({ textValue, urlValue, fileNames, result }) {
  const subject = getAuditSubject({ textValue, urlValue, fileNames })
  const details = []

  if (result) {
    details.push(`${getRiskLabel(result)}风险`)
  }

  const keywords = getResultKeywords(result)
  if (keywords.length > 0) {
    details.push(`关注${keywords.join('、')}`)
  } else if (result?.summary) {
    details.push(compactText(result.summary, '', 18))
  }

  return compactText([subject, ...details].filter(Boolean).join(' · '), '新合规审核', HISTORY_TITLE_MAX_LENGTH)
}

function getConversationInput(conversation) {
  const input = conversation?.input || {}
  return {
    textValue: input.text || '',
    urlValue: input.url || conversation?.result?.source_url || '',
    fileNames: Array.isArray(input.fileNames) ? input.fileNames : [],
  }
}

function getConversationDisplayTitle(conversation) {
  const input = getConversationInput(conversation)
  const hasAuditableInput = input.textValue || input.urlValue || input.fileNames.length > 0 || conversation?.result
  if (!hasAuditableInput && conversation?.title) {
    return compactText(conversation.title, '新合规审核', HISTORY_TITLE_MAX_LENGTH)
  }
  return buildConversationTitle({
    ...input,
    result: conversation?.result || null,
  }) || compactText(conversation?.title, '新合规审核', HISTORY_TITLE_MAX_LENGTH)
}

function normalizeStoredConversation(item) {
  if (!item || typeof item !== 'object') return null
  const input = getConversationInput(item)
  const preview = item.preview || buildInputSummary(input)
  return {
    ...item,
    title: getConversationDisplayTitle(item),
    preview: compactText(preview, '新合规审核', HISTORY_PREVIEW_MAX_LENGTH),
  }
}

function groupConversationsByDate(conversations) {
  const today = new Date()
  const yesterday = new Date()
  yesterday.setDate(today.getDate() - 1)

  const keyForDate = (value) => {
    const date = value ? new Date(value) : null
    if (!date || Number.isNaN(date.getTime())) return '更早'
    const sameDay = (a, b) =>
      a.getFullYear() === b.getFullYear() &&
      a.getMonth() === b.getMonth() &&
      a.getDate() === b.getDate()
    if (sameDay(date, today)) return '今天'
    if (sameDay(date, yesterday)) return '昨天'
    return new Intl.DateTimeFormat('zh-CN', { month: '2-digit', day: '2-digit' }).format(date)
  }

  return conversations.reduce((groups, item) => {
    const key = keyForDate(item.updatedAt || item.createdAt)
    if (!groups[key]) groups[key] = []
    groups[key].push(item)
    return groups
  }, {})
}

function getAuditStats(conversations) {
  return conversations.reduce(
    (stats, item) => {
      if (!item.result) return stats
      stats.total += 1
      if (isHighRisk(item.result)) stats.high += 1
      if (item.result.requires_review) stats.review += 1
      return stats
    },
    { total: 0, high: 0, review: 0 },
  )
}

function normalizeViolationText(item) {
  if (typeof item === 'string') return item
  return item?.description || item?.reason || '未提供具体说明'
}

function ResultSections({ result }) {
  if (!result) {
    return (
      <div className="result-empty">
        <SafetyCertificateOutlined />
        <Title level={4}>等待审核材料</Title>
        <Paragraph type="secondary">
          提交文本、网页或附件后，这里会返回风险、结论、原因、引用依据与修改建议。
        </Paragraph>
      </div>
    )
  }

  const hitClauses =
    (Array.isArray(result?.hit_clauses) && result.hit_clauses.length > 0
      ? result.hit_clauses
      : null) ||
    (Array.isArray(result?.violations)
      ? [
          ...new Set(
            result.violations
              .map((v) => (v && v.law_ref ? String(v.law_ref).trim() : ''))
              .filter(Boolean),
          ),
        ]
      : [])
  const violations = Array.isArray(result.violations) ? result.violations : []
  const suggestions = Array.isArray(result.suggestions) ? result.suggestions : []
  const sources = Array.isArray(result.rag_sources) ? result.rag_sources : []
  const riskTone = getRiskTone(result)

  return (
    <div className="result-stack">
      <section className={`risk-overview risk-${riskTone}`}>
        <div>
          <div className="risk-badge-row">
            <Tag color={getRiskColor(result)}>{getRiskLabel(result)}</Tag>
            {result.requires_review && <Tag color="purple">需人工复核</Tag>}
          </div>
          <Title level={3}>风险评分 {result.risk_score ?? '-'}</Title>
          <Paragraph>{result.summary || '审核已完成，建议结合具体原因和引用依据进行发布前复核。'}</Paragraph>
        </div>
        <div className="risk-score-card">
          <span>{result.risk_score ?? '-'}</span>
          <small>Score</small>
        </div>
      </section>

      {Array.isArray(result?.warnings) && result.warnings.length > 0 && (
        <Alert
          type="warning"
          showIcon
          message="提示"
          description={
            <ul className="plain-list">
              {result.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          }
        />
      )}

      <section className="result-section">
        <div className="section-heading">
          <span>
            <WarningOutlined /> 风险
          </span>
        </div>
        <Space wrap>
          <Tag color={getRiskColor(result)}>风险等级：{getRiskLabel(result)}</Tag>
          {result.keyword_triggered && <Tag color="orange">关键词命中</Tag>}
          {result.risk_level_code && <Tag>{String(result.risk_level_code)}</Tag>}
        </Space>
      </section>

      <section className="result-section">
        <div className="section-heading">
          <span>
            <AuditOutlined /> 结论
          </span>
        </div>
        <Paragraph>{result.summary || '未返回摘要结论。'}</Paragraph>
      </section>

      <section className="result-section">
        <div className="section-heading">
          <span>
            <ExclamationCircleOutlined /> 具体原因
          </span>
        </div>
        {violations.length > 0 ? (
          <List
            size="small"
            dataSource={violations.slice(0, 4)}
            renderItem={(item) => (
              <List.Item>
                <div className="reason-row">
                  <Text>{normalizeViolationText(item)}</Text>
                  {item?.severity && <Tag>{item.severity}</Tag>}
                </div>
              </List.Item>
            )}
          />
        ) : (
          <Text type="secondary">未返回明确违规原因。</Text>
        )}
      </section>

      <section className="result-section">
        <div className="section-heading">
          <span>
            <FileSearchOutlined /> 引用依据
          </span>
        </div>
        {hitClauses.length > 0 || sources.length > 0 ? (
          <Space wrap>
            {hitClauses.slice(0, 6).map((item) => (
              <Tag key={item}>{item}</Tag>
            ))}
            {sources.slice(0, 4).map((item) => (
              <Tag key={item} color="blue">
                {item}
              </Tag>
            ))}
          </Space>
        ) : (
          <Text type="secondary">暂无引用依据。</Text>
        )}
      </section>

      <section className="result-section">
        <div className="section-heading">
          <span>
            <CheckCircleOutlined /> 建议修改
          </span>
        </div>
        {suggestions.length > 0 ? (
          <List size="small" dataSource={suggestions.slice(0, 5)} renderItem={(t) => <List.Item>{t}</List.Item>} />
        ) : (
          <Text type="secondary">暂无修改建议。</Text>
        )}
      </section>
    </div>
  )
}

export default function QueryPage() {
  const [form] = Form.useForm()
  const watchedFiles = Form.useWatch('files', form) || []
  const [projects, setProjects] = useState([])
  const [projectsLoading, setProjectsLoading] = useState(true)
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState(null)
  const [submitError, setSubmitError] = useState(null)
  const [conversations, setConversations] = useState(() => readStoredConversations())
  const [activeConversationId, setActiveConversationId] = useState(null)
  const [columnWidths, setColumnWidths] = useState(null)
  const submitLock = useRef(false)
  const activeConversationIdRef = useRef(activeConversationId)
  const workspaceRef = useRef(null)
  const columnWidthsRef = useRef(columnWidths)

  const activeConversation = useMemo(
    () => conversations.find((item) => item.id === activeConversationId) || null,
    [activeConversationId, conversations],
  )
  const groupedConversations = useMemo(
    () => groupConversationsByDate(conversations),
    [conversations],
  )
  const auditStats = useMemo(() => getAuditStats(conversations), [conversations])
  const defaultProjectId = projects[0]?.id
  const queryWorkspaceStyle = useMemo(
    () => (
      columnWidths
        ? {
            gridTemplateColumns: `${columnWidths[0]}px ${COLUMN_RESIZER_WIDTH}px ${columnWidths[1]}px ${COLUMN_RESIZER_WIDTH}px ${columnWidths[2]}px`,
          }
        : undefined
    ),
    [columnWidths],
  )

  useEffect(() => {
    activeConversationIdRef.current = activeConversationId
  }, [activeConversationId])

  useEffect(() => {
    columnWidthsRef.current = columnWidths
  }, [columnWidths])

  const setActiveConversation = (id) => {
    activeConversationIdRef.current = id
    setActiveConversationId(id)
  }

  const getWorkspaceWidth = useCallback(() => {
    return workspaceRef.current?.getBoundingClientRect().width || 0
  }, [])

  const getResolvedColumnWidths = useCallback(() => {
    const containerWidth = getWorkspaceWidth()
    return columnWidthsRef.current || getDefaultColumnWidths(containerWidth)
  }, [getWorkspaceWidth])

  const applyColumnResize = useCallback(
    (dividerIndex, delta) => {
      const containerWidth = getWorkspaceWidth()
      if (!containerWidth) return

      setColumnWidths((currentWidths) => {
        const baseWidths = currentWidths || getDefaultColumnWidths(containerWidth)
        return resizeColumnPair(baseWidths, dividerIndex, delta)
      })
    },
    [getWorkspaceWidth],
  )

  const startColumnResize = useCallback(
    (event, dividerIndex) => {
      if (event.pointerType === 'mouse' && event.button !== 0) return
      event.preventDefault()

      const startX = event.clientX
      const startWidths = getResolvedColumnWidths()
      document.body.classList.add('is-resizing-query-layout')

      const handlePointerMove = (moveEvent) => {
        const delta = moveEvent.clientX - startX
        setColumnWidths(resizeColumnPair(startWidths, dividerIndex, delta))
      }

      const stopResize = () => {
        document.body.classList.remove('is-resizing-query-layout')
        window.removeEventListener('pointermove', handlePointerMove)
        window.removeEventListener('pointerup', stopResize)
        window.removeEventListener('pointercancel', stopResize)
      }

      window.addEventListener('pointermove', handlePointerMove)
      window.addEventListener('pointerup', stopResize)
      window.addEventListener('pointercancel', stopResize)
    },
    [getResolvedColumnWidths],
  )

  const handleColumnResizerKeyDown = useCallback(
    (event, dividerIndex) => {
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
      event.preventDefault()
      const direction = event.key === 'ArrowRight' ? 1 : -1
      applyColumnResize(dividerIndex, direction * KEYBOARD_RESIZE_STEP)
    },
    [applyColumnResize],
  )

  useEffect(() => {
    const handleResize = () => {
      setColumnWidths((currentWidths) => {
        if (!currentWidths) return null
        return fitColumnWidths(currentWidths, getWorkspaceWidth())
      })
    }

    window.addEventListener('resize', handleResize)
    return () => window.removeEventListener('resize', handleResize)
  }, [getWorkspaceWidth])

  useEffect(() => {
    setProjectsLoading(true)
    api
      .get('/projects')
      .then((res) => {
        const loadedProjects = Array.isArray(res.data) ? res.data : []
        setProjects(loadedProjects)
        if (loadedProjects[0]?.id && !form.getFieldValue('project_id')) {
          form.setFieldsValue({ project_id: loadedProjects[0].id })
        }
      })
      .catch(() => message.error('加载项目列表失败'))
      .finally(() => setProjectsLoading(false))
  }, [form])

  useEffect(() => {
    try {
      window.localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(conversations.slice(0, 30)))
    } catch {
      // Local history is a convenience feature; a storage failure should not block auditing.
    }
  }, [conversations])

  const startNewConversation = () => {
    setActiveConversation(null)
    setResult(null)
    setSubmitError(null)
    form.resetFields()
    if (defaultProjectId) {
      form.setFieldsValue({ project_id: defaultProjectId })
    }
  }

  const selectConversation = (conversation) => {
    setActiveConversation(conversation.id)
    setResult(conversation.result || null)
    setSubmitError(null)
    form.setFieldsValue({
      project_id: conversation.project_id,
      text: '',
      url: '',
      files: [],
    })
  }

  const archiveConversation = async (event, conversation) => {
    event?.stopPropagation?.()
    const queryId = conversation.result?.query_id || conversation.query_id
    try {
      if (queryId) {
        await api.put(`/queries/${queryId}/archive`)
      }
      setConversations((items) => items.filter((item) => item.id !== conversation.id))
      if (activeConversationId === conversation.id) startNewConversation()
      message.success('已归档对话')
    } catch (e) {
      message.error(formatRequestError(e))
    }
  }

  const beforeUpload = (file) => {
    if (file.size > MAX_FILE_SIZE) {
      message.error(`${file.name} 超过 ${MAX_FILE_SIZE_MB}M，请压缩后再上传`)
      return Upload.LIST_IGNORE
    }
    return false
  }

  const onFinish = async (values) => {
    if (submitLock.current || loading) return
    const fileList = values.files || []
    const oversizedFile = fileList.find((f) => (f.originFileObj || f).size > MAX_FILE_SIZE)
    if (oversizedFile) {
      message.warning(`单个文件不能超过 ${MAX_FILE_SIZE_MB}M`)
      return
    }

    const textValue = values.text?.trim()
    const urlValue = values.url?.trim()
    if (textValue && urlValue) {
      message.warning('待审核文本与网页网址请二选一填写')
      return
    }
    const imageFileCount = countSelectedImageFiles(fileList)
    if (imageFileCount > 1) {
      message.info(
        `已选择 ${imageFileCount} 张图片：系统将尝试对全部图片进行 AI 视觉审核。`,
        6,
      )
    }
    const fd = new FormData()
    fd.append('project_id', values.project_id)
    if (textValue) fd.append('text', textValue)
    if (urlValue) fd.append('url', urlValue)
    fileList.slice(0, 5).forEach((f) => {
      if (f.originFileObj) fd.append('files', f.originFileObj)
    })
    const hasFiles = fileList.some((f) => f.originFileObj)
    if (!textValue && !urlValue && !hasFiles) {
      message.warning('请输入文字、网页网址或上传附件')
      return
    }

    const fileNames = getFileNames(fileList)
    const inputSummary = buildInputSummary({ textValue, urlValue, fileNames })
    const project = projects.find((item) => item.id === values.project_id)
    const projectName = project?.name || '未命名项目'
    const createdAt = new Date().toISOString()
    const conversationId = activeConversationId || createConversationId()

    submitLock.current = true
    setLoading(true)
    setResult(null)
    setSubmitError(null)
    setActiveConversation(conversationId)

    try {
      const res = await api.post('/query', fd)
      const nextResult = res.data
      const nextConversation = {
        id: conversationId,
        title: buildConversationTitle({
          textValue,
          urlValue,
          fileNames,
          result: nextResult,
        }),
        preview: inputSummary,
        project_id: values.project_id,
        projectName,
        riskLevel: nextResult.risk_level,
        riskLevelCode: nextResult.risk_level_code,
        query_id: nextResult.query_id,
        result: nextResult,
        input: {
          text: textValue,
          url: urlValue,
          fileNames,
        },
        createdAt: activeConversation?.createdAt || createdAt,
        updatedAt: new Date().toISOString(),
      }

      setConversations((items) => {
        const withoutCurrent = items.filter((item) => item.id !== conversationId)
        return [nextConversation, ...withoutCurrent].slice(0, 30)
      })
      if (activeConversationIdRef.current === conversationId) {
        setResult(nextResult)
        form.setFieldsValue({ text: '', url: '', files: [] })
      }
      message.success('审核完成')
    } catch (e) {
      const msgText = formatRequestError(e)
      if (activeConversationIdRef.current === conversationId) {
        setSubmitError(msgText)
      }
      message.error(msgText)
    } finally {
      setLoading(false)
      submitLock.current = false
    }
  }

  return (
    <div className="query-workspace" ref={workspaceRef} style={queryWorkspaceStyle}>
      <aside className="history-column">
        <div className="brand-block">
          <div className="brand-mark">
            <SafetyCertificateOutlined />
          </div>
          <div>
            <div className="brand-title">法务合规审核助手</div>
            <div className="brand-subtitle">Compliance Review</div>
          </div>
        </div>

        <Button type="primary" icon={<PlusOutlined />} block size="large" onClick={startNewConversation}>
          新建审核
        </Button>

        <div className="sidebar-stats">
          <div>
            <span>{auditStats.total}</span>
            <small>历史审核</small>
          </div>
          <div>
            <span>{auditStats.high}</span>
            <small>高风险</small>
          </div>
          <div>
            <span>{auditStats.review}</span>
            <small>待复核</small>
          </div>
        </div>

        <div className="history-section">
          <div className="sidebar-heading">
            <span>
              <HistoryOutlined /> 历史记录
            </span>
            <Tag>{conversations.length}</Tag>
          </div>

          <div className="conversation-list">
            {conversations.length === 0 ? (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无历史记录" />
            ) : (
              Object.entries(groupedConversations).map(([dateLabel, items]) => (
                <div className="history-group" key={dateLabel}>
                  <div className="history-group-title">{dateLabel}</div>
                  {items.map((conversation) => {
                    const conversationTitle = getConversationDisplayTitle(conversation)
                    return (
                      <div
                        key={conversation.id}
                        className={`conversation-item ${conversation.id === activeConversationId ? 'active' : ''}`}
                        role="button"
                        tabIndex={0}
                        onClick={() => selectConversation(conversation)}
                        onKeyDown={(event) => {
                          if (event.key === 'Enter') selectConversation(conversation)
                        }}
                      >
                        <div className="conversation-item-head">
                          <FileTextOutlined />
                          <Tooltip title={conversationTitle}>
                            <Text className="conversation-title">{conversationTitle}</Text>
                          </Tooltip>
                          <Popconfirm
                            title="归档这条对话？"
                            description="归档后可在后台管理的已归档对话中查看。"
                            okText="归档"
                            cancelText="取消"
                            placement="right"
                            onConfirm={(event) => archiveConversation(event, conversation)}
                          >
                            <Tooltip title="归档对话">
                              <Button
                                type="text"
                                size="small"
                                icon={<InboxOutlined />}
                                onClick={(event) => event.stopPropagation()}
                              />
                            </Tooltip>
                          </Popconfirm>
                        </div>
                        <div className="conversation-preview">{conversation.preview}</div>
                        <div className="conversation-meta">
                          <span>{conversation.projectName}</span>
                          <Tag color={getRiskColor(conversation.result)}>{getRiskLabel(conversation.result)}</Tag>
                        </div>
                        <div className="conversation-time">
                          <ClockCircleOutlined /> {formatConversationTime(conversation.updatedAt)}
                        </div>
                      </div>
                    )
                  })}
                </div>
              ))
            )}
          </div>
        </div>

        <a className="admin-entry" href="/admin">
          <AppstoreOutlined />
          后台管理
        </a>
      </aside>

      <div
        className="column-resizer"
        role="separator"
        aria-label="调整历史记录与提交材料栏宽"
        aria-orientation="vertical"
        tabIndex={0}
        onPointerDown={(event) => startColumnResize(event, 0)}
        onKeyDown={(event) => handleColumnResizerKeyDown(event, 0)}
      >
        <span />
      </div>

      <main className="submit-column">
        <div className="column-head">
          <div>
            <div className="eyebrow">Submit</div>
            <Title level={3}>提交审核材料</Title>
          </div>
          <Tag color="processing">前台免登录</Tag>
        </div>

        {submitError && (
          <Alert
            type="error"
            showIcon
            message="提交失败"
            description={submitError}
            closable
            onClose={() => setSubmitError(null)}
          />
        )}

        <Form form={form} layout="vertical" onFinish={onFinish} className="submit-form">
          {loading && (
            <Alert
              className="submit-progress-alert"
              type="info"
              showIcon
              message="正在审核当前材料"
              description="提交内容已锁定，仍可切换左侧历史记录查看其他审核结果。"
            />
          )}

          <div className="submit-scroll-area">
            <Form.Item name="project_id" label="项目" rules={[{ required: true, message: '请选择项目' }]}>
              <Select
                placeholder="选择项目"
                loading={projectsLoading}
                disabled={projectsLoading || loading}
                options={projects.map((p) => ({ label: p.name, value: p.id }))}
                showSearch
                optionFilterProp="label"
              />
            </Form.Item>

            <Form.Item name="text" label="待审核文本">
              <Input.TextArea
                rows={6}
                placeholder="粘贴广告文案、活动规则、合同条款等"
                disabled={loading}
                showCount
                maxLength={6000}
              />
            </Form.Item>

            <Form.Item
              name="url"
              label="网页地址"
              rules={[{ type: 'url', message: '请输入有效的网址（以 http:// 或 https:// 开头）' }]}
            >
              <Input allowClear prefix={<LinkOutlined />} placeholder="https://example.com/page" disabled={loading} />
            </Form.Item>

            <Form.Item
              name="files"
              label="附件"
              valuePropName="fileList"
              getValueFromEvent={(e) => e?.fileList ?? []}
            >
              <Dragger
                multiple
                beforeUpload={beforeUpload}
                maxCount={5}
                disabled={loading}
                className="material-uploader"
              >
                <p className="ant-upload-drag-icon">
                  <InboxOutlined />
                </p>
                <p className="ant-upload-text">拖拽文件到此处，或点击上传</p>
                <p className="ant-upload-hint">支持 PDF / Word / Excel / 图片，单个文件不超过 10M</p>
              </Dragger>
            </Form.Item>

            <div className="attachment-summary">
              <div className="attachment-summary-head">
                <span>已选附件</span>
                <Tag>{watchedFiles.length}</Tag>
              </div>
              {watchedFiles.length > 0 ? (
                watchedFiles.map((file) => (
                  <div className="attachment-row" key={file.uid || file.name}>
                    <FileTextOutlined />
                    <Text ellipsis>{file.name}</Text>
                    <small>{(((file.originFileObj || file).size || 0) / 1024 / 1024).toFixed(2)}M</small>
                  </div>
                ))
              ) : (
                <Text type="secondary">暂无附件</Text>
              )}
            </div>
          </div>

          <div className="submit-action-bar">
            <Button type="primary" htmlType="submit" icon={<SendOutlined />} loading={loading} disabled={loading} block size="large">
              开始审核
            </Button>
          </div>
        </Form>
      </main>

      <div
        className="column-resizer"
        role="separator"
        aria-label="调整提交材料与审核结果栏宽"
        aria-orientation="vertical"
        tabIndex={0}
        onPointerDown={(event) => startColumnResize(event, 1)}
        onKeyDown={(event) => handleColumnResizerKeyDown(event, 1)}
      >
        <span />
      </div>

      <aside className="result-column">
        <div className="result-header">
          <div>
            <div className="eyebrow">Result</div>
            <Title level={2}>审核结果</Title>
          </div>
        </div>
        <ResultSections result={result} />
      </aside>
    </div>
  )
}
