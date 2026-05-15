import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  Alert,
  Button,
  Empty,
  Form,
  Input,
  List,
  Select,
  Space,
  Spin,
  Tag,
  Tooltip,
  Typography,
  Upload,
  message,
} from 'antd'
import {
  AppstoreOutlined,
  DeleteOutlined,
  FileTextOutlined,
  HistoryOutlined,
  LinkOutlined,
  MessageOutlined,
  PlusOutlined,
  SafetyCertificateOutlined,
  SendOutlined,
  UploadOutlined,
  WarningOutlined,
} from '@ant-design/icons'
import { api } from '../../utils/api'
import { countSelectedImageFiles } from '../../utils/queryUpload'
import './QueryPage.css'

const { Paragraph, Text, Title } = Typography
const HISTORY_STORAGE_KEY = 'legal-compliance-query-conversations-v1'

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
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function createConversationId() {
  return `conversation-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function compactText(value, fallback = '新合规审核') {
  const normalized = String(value || '')
    .replace(/\s+/g, ' ')
    .trim()
  if (!normalized) return fallback
  return normalized.length > 32 ? `${normalized.slice(0, 32)}...` : normalized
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

function getFileNames(fileList) {
  return fileList.map((f) => f.name).filter(Boolean)
}

function buildInputSummary({ textValue, urlValue, fileNames }) {
  if (textValue) return compactText(textValue, '文本审核')
  if (urlValue) return compactText(urlValue, '网页审核')
  if (fileNames.length > 0) return compactText(fileNames.join('、'), '附件审核')
  return '新合规审核'
}

function ResultSections({ result }) {
  if (!result) {
    return (
      <div className="result-empty">
        <SafetyCertificateOutlined />
        <Title level={4}>等待审核内容</Title>
        <Paragraph type="secondary">
          提交文本、网页或附件后，这里会展示风险等级、命中依据和修改建议。
        </Paragraph>
      </div>
    )
  }

  const high = isHighRisk(result)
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

  const showKeywordSection =
    Array.isArray(result?.triggered_keywords) && result.triggered_keywords.length > 0

  return (
    <div className="result-stack">
      {high && (
        <Alert
          type="error"
          showIcon
          icon={<WarningOutlined />}
          message="高风险"
          description="该内容风险等级为高，发布前请务必人工复核并按建议修改。"
        />
      )}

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
          <span>审核结论</span>
          {result.risk_level != null && <Tag color={getRiskColor(result)}>{result.risk_level}</Tag>}
        </div>
        <Space wrap>
          <Text>记录 ID：</Text>
          <Text code>{result.query_id}</Text>
          {result.risk_level_code && <Tag color={getRiskColor(result)}>{String(result.risk_level_code)}</Tag>}
          {result.risk_score != null && <Tag>评分 {result.risk_score}</Tag>}
          {result.keyword_triggered && <Tag color="orange">关键词命中</Tag>}
          {result.requires_review && <Tag color="purple">需人工复核</Tag>}
        </Space>
      </section>

      {result.summary && (
        <section className="result-section">
          <div className="section-heading">摘要</div>
          <Paragraph>{result.summary}</Paragraph>
        </section>
      )}

      {hitClauses.length > 0 && (
        <section className="result-section">
          <div className="section-heading">命中条款 / 依据</div>
          <List size="small" dataSource={hitClauses} renderItem={(item) => <List.Item>{item}</List.Item>} />
        </section>
      )}

      {showKeywordSection && (
        <section className="result-section">
          <div className="section-heading">命中关键词</div>
          <Space wrap>
            {result.triggered_keywords.map((k) => (
              <Tag key={k} color="orange">
                {k}
              </Tag>
            ))}
          </Space>
        </section>
      )}

      {Array.isArray(result.violations) && result.violations.length > 0 && (
        <section className="result-section">
          <div className="section-heading">违规点</div>
          <List
            size="small"
            dataSource={result.violations}
            renderItem={(item) => (
              <List.Item>
                <div>
                  <Text strong>{item.description || '（无描述）'}</Text>
                  <div className="violation-meta">
                    <Text type="secondary">{item.law_ref || '-'}</Text>
                    {item.severity && <Tag>{item.severity}</Tag>}
                  </div>
                </div>
              </List.Item>
            )}
          />
        </section>
      )}

      {Array.isArray(result.suggestions) && result.suggestions.length > 0 && (
        <section className="result-section">
          <div className="section-heading">修改建议</div>
          <List size="small" dataSource={result.suggestions} renderItem={(t) => <List.Item>{t}</List.Item>} />
        </section>
      )}

      {Array.isArray(result.rag_sources) && result.rag_sources.length > 0 && (
        <section className="result-section">
          <div className="section-heading">知识库参考</div>
          <List size="small" dataSource={result.rag_sources} renderItem={(t) => <List.Item>{t}</List.Item>} />
        </section>
      )}
    </div>
  )
}

export default function QueryPage() {
  const [form] = Form.useForm()
  const watchedProjectId = Form.useWatch('project_id', form)
  const [projects, setProjects] = useState([])
  const [projectsLoading, setProjectsLoading] = useState(true)
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState(null)
  const [submitError, setSubmitError] = useState(null)
  const [conversations, setConversations] = useState(() => readStoredConversations())
  const [activeConversationId, setActiveConversationId] = useState(null)
  const submitLock = useRef(false)

  const activeConversation = useMemo(
    () => conversations.find((item) => item.id === activeConversationId) || null,
    [activeConversationId, conversations],
  )

  useEffect(() => {
    setProjectsLoading(true)
    api
      .get('/projects')
      .then((res) => setProjects(res.data || []))
      .catch(() => message.error('加载项目列表失败'))
      .finally(() => setProjectsLoading(false))
  }, [])

  useEffect(() => {
    try {
      window.localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(conversations.slice(0, 30)))
    } catch {
      // Local history is a convenience feature; a storage failure should not block auditing.
    }
  }, [conversations])

  const startNewConversation = () => {
    setActiveConversationId(null)
    setResult(null)
    setSubmitError(null)
    form.resetFields()
  }

  const selectConversation = (conversation) => {
    setActiveConversationId(conversation.id)
    setResult(conversation.result || null)
    setSubmitError(null)
    form.setFieldsValue({
      project_id: conversation.project_id,
      text: '',
      url: '',
      files: [],
    })
  }

  const deleteConversation = (event, id) => {
    event.stopPropagation()
    setConversations((items) => items.filter((item) => item.id !== id))
    if (activeConversationId === id) startNewConversation()
  }

  const onFinish = async (values) => {
    if (submitLock.current || loading) return
    const fileList = values.files || []
    const textValue = values.text?.trim()
    const urlValue = values.url?.trim()
    if (textValue && urlValue) {
      message.warning('待审核文本与网页网址请二选一填写')
      return
    }
    const imageFileCount = countSelectedImageFiles(fileList)
    if (imageFileCount > 1) {
      message.info(
        `已选择 ${imageFileCount} 张图片：系统将仅对首张图片进行 AI 视觉审核，其余图片已上传并可在后台记录中查看。`,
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
    const previousMessages = activeConversation?.messages || []
    const userMessage = {
      id: `${conversationId}-user-${createdAt}`,
      role: 'user',
      text: textValue,
      url: urlValue,
      fileNames,
      createdAt,
    }

    submitLock.current = true
    setLoading(true)
    setResult(null)
    setSubmitError(null)
    setActiveConversationId(conversationId)

    try {
      const res = await api.post('/query', fd)
      const nextResult = res.data
      const assistantMessage = {
        id: `${conversationId}-assistant-${createdAt}`,
        role: 'assistant',
        summary: nextResult.summary || '审核已完成，请查看右侧结论。',
        result: nextResult,
        createdAt: new Date().toISOString(),
      }
      const nextConversation = {
        id: conversationId,
        title: compactText(inputSummary, '新合规审核'),
        preview: inputSummary,
        project_id: values.project_id,
        projectName,
        riskLevel: nextResult.risk_level,
        riskLevelCode: nextResult.risk_level_code,
        result: nextResult,
        messages: [...previousMessages, userMessage, assistantMessage],
        createdAt: activeConversation?.createdAt || createdAt,
        updatedAt: new Date().toISOString(),
      }

      setResult(nextResult)
      setConversations((items) => {
        const withoutCurrent = items.filter((item) => item.id !== conversationId)
        return [nextConversation, ...withoutCurrent].slice(0, 30)
      })
      form.setFieldsValue({ text: '', url: '', files: [] })
      message.success('分析完成')
    } catch (e) {
      const msgText = formatRequestError(e)
      setSubmitError(msgText)
      message.error(msgText)
    } finally {
      setLoading(false)
      submitLock.current = false
    }
  }

  const selectedProjectName =
    activeConversation?.projectName ||
    projects.find((item) => item.id === watchedProjectId)?.name ||
    '选择项目后开始审核'

  return (
    <div className="query-workspace">
      <aside className="conversation-sidebar">
        <div className="brand-block">
          <div className="brand-mark">
            <SafetyCertificateOutlined />
          </div>
          <div>
            <div className="brand-title">法务合规审核</div>
            <div className="brand-subtitle">AI Compliance Desk</div>
          </div>
        </div>

        <Button type="primary" icon={<PlusOutlined />} block size="large" onClick={startNewConversation}>
          新对话
        </Button>

        <div className="sidebar-heading">
          <span>
            <HistoryOutlined /> 历史对话
          </span>
          <Tag>{conversations.length}</Tag>
        </div>

        <div className="conversation-list">
          {conversations.length === 0 ? (
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无历史对话" />
          ) : (
            conversations.map((conversation) => (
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
                  <MessageOutlined />
                  <Text ellipsis>{conversation.title}</Text>
                  <Tooltip title="删除历史">
                    <Button
                      type="text"
                      size="small"
                      icon={<DeleteOutlined />}
                      onClick={(event) => deleteConversation(event, conversation.id)}
                    />
                  </Tooltip>
                </div>
                <div className="conversation-preview">{conversation.preview}</div>
                <div className="conversation-meta">
                  <span>{conversation.projectName}</span>
                  <span>{formatConversationTime(conversation.updatedAt)}</span>
                </div>
              </div>
            ))
          )}
        </div>

        <a className="admin-entry" href="/admin">
          <AppstoreOutlined />
          后台管理
        </a>
      </aside>

      <main className="chat-column">
        <header className="chat-header">
          <div>
            <Title level={2}>合规审核工作台</Title>
            <Paragraph type="secondary">
              像桌面端 AI 助手一样整理审核输入、对话上下文和结论依据。
            </Paragraph>
          </div>
          <div className="header-status">
            <Tag color="processing">前台免登录</Tag>
            <Tag>{selectedProjectName}</Tag>
          </div>
        </header>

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

        <section className="messages-panel">
          <Spin spinning={loading} tip="正在分析，请稍候...">
            {!activeConversation?.messages?.length && !loading ? (
              <div className="empty-chat">
                <FileTextOutlined />
                <Title level={3}>开始一次合规审核</Title>
                <Paragraph type="secondary">
                  选择项目后，可以输入待审核文案、粘贴网页网址或上传 PDF / Word / Excel / 图片附件。
                </Paragraph>
              </div>
            ) : (
              <div className="message-list">
                {activeConversation?.messages?.map((item) => (
                  <article key={item.id} className={`message-row ${item.role}`}>
                    <div className="message-avatar">{item.role === 'user' ? '你' : 'AI'}</div>
                    <div className="message-bubble">
                      {item.role === 'user' ? (
                        <>
                          <div className="message-title">待审核内容</div>
                          {item.text && <Paragraph>{item.text}</Paragraph>}
                          {item.url && (
                            <Paragraph>
                              <LinkOutlined /> {item.url}
                            </Paragraph>
                          )}
                          {item.fileNames?.length > 0 && (
                            <Space wrap>
                              {item.fileNames.map((name) => (
                                <Tag key={name} icon={<FileTextOutlined />}>
                                  {name}
                                </Tag>
                              ))}
                            </Space>
                          )}
                        </>
                      ) : (
                        <>
                          <div className="message-title">审核回复</div>
                          <Paragraph>{item.summary}</Paragraph>
                          <Space wrap>
                            {item.result?.risk_level && (
                              <Tag color={getRiskColor(item.result)}>风险等级：{item.result.risk_level}</Tag>
                            )}
                            {item.result?.requires_review && <Tag color="purple">需人工复核</Tag>}
                          </Space>
                        </>
                      )}
                    </div>
                  </article>
                ))}
                {loading && (
                  <article className="message-row assistant">
                    <div className="message-avatar">AI</div>
                    <div className="message-bubble">
                      <div className="message-title">正在生成审核结论</div>
                      <Paragraph type="secondary">正在读取内容、匹配规则并整理修改建议。</Paragraph>
                    </div>
                  </article>
                )}
              </div>
            )}
          </Spin>
        </section>

        <Form form={form} layout="vertical" onFinish={onFinish} className="composer-panel">
          <div className="composer-grid">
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
            <Form.Item
              name="url"
              label="网页网址"
              rules={[{ type: 'url', message: '请输入有效的网址（以 http:// 或 https:// 开头）' }]}
            >
              <Input
                allowClear
                prefix={<LinkOutlined />}
                placeholder="可粘贴网页地址，与待审核文本二选一"
                disabled={loading}
              />
            </Form.Item>
          </div>
          <Form.Item name="text" label="待审核文本">
            <Input.TextArea rows={4} placeholder="粘贴广告文案、活动规则、合同条款等" disabled={loading} />
          </Form.Item>
          <div className="composer-actions">
            <Form.Item
              name="files"
              label="附件"
              valuePropName="fileList"
              getValueFromEvent={(e) => e?.fileList ?? []}
            >
              <Upload multiple beforeUpload={() => false} maxCount={5} disabled={loading}>
                <Button icon={<UploadOutlined />} disabled={loading}>
                  选择文件
                </Button>
              </Upload>
            </Form.Item>
            <Button type="primary" htmlType="submit" icon={<SendOutlined />} loading={loading} disabled={loading}>
              提交审核
            </Button>
          </div>
        </Form>
      </main>

      <aside className="result-column">
        <div className="result-panel">
          <div className="result-panel-head">
            <div>
              <div className="eyebrow">Review Result</div>
              <Title level={3}>审核结果</Title>
            </div>
            {result?.risk_level && <Tag color={getRiskColor(result)}>{result.risk_level}</Tag>}
          </div>
          <ResultSections result={result} />
        </div>
      </aside>
    </div>
  )
}
