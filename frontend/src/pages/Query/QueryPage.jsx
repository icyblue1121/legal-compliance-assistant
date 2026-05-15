import React, { useEffect, useRef, useState } from 'react'
import {
  Card,
  Form,
  Select,
  Input,
  Button,
  Upload,
  message,
  Typography,
  Tag,
  List,
  Space,
  Divider,
  Alert,
  Spin,
} from 'antd'
import { UploadOutlined, WarningOutlined } from '@ant-design/icons'
import { api } from '../../utils/api'
import { countSelectedImageFiles } from '../../utils/queryUpload'

const { Title, Paragraph, Text } = Typography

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

export default function QueryPage() {
  const [form] = Form.useForm()
  const [projects, setProjects] = useState([])
  const [projectsLoading, setProjectsLoading] = useState(true)
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState(null)
  const [submitError, setSubmitError] = useState(null)
  const submitLock = useRef(false)

  useEffect(() => {
    setProjectsLoading(true)
    api
      .get('/projects')
      .then((res) => setProjects(res.data || []))
      .catch(() => message.error('加载项目列表失败'))
      .finally(() => setProjectsLoading(false))
  }, [])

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
    submitLock.current = true
    setLoading(true)
    setResult(null)
    setSubmitError(null)
    try {
      const res = await api.post('/query', fd)
      setResult(res.data)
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
              .filter(Boolean)
          ),
        ]
      : [])

  const showKeywordSection =
    Array.isArray(result?.triggered_keywords) && result.triggered_keywords.length > 0

  return (
    <div style={{ maxWidth: 960, margin: '24px auto', padding: '0 16px' }}>
      <Title level={3} style={{ marginBottom: 8 }}>
        法务合规审核
      </Title>
      <Paragraph type="secondary">
        选择项目，输入待审核文案、粘贴网页网址或上传附件（PDF/Word/Excel/图片等），最多 5 个文件。若一次选择多张图片，AI 视觉审核仅分析首张图片，其余仍会保存并可在后台查看。
      </Paragraph>

      <Card>
        <Spin spinning={loading} tip="正在分析，请稍候…">
          <Form form={form} layout="vertical" onFinish={onFinish}>
            <Form.Item name="project_id" label="项目" rules={[{ required: true, message: '请选择项目' }]}>
              <Select
                placeholder="选择项目"
                loading={projectsLoading}
                disabled={projectsLoading}
                options={projects.map((p) => ({ label: p.name, value: p.id }))}
                showSearch
                optionFilterProp="label"
              />
            </Form.Item>
            <Form.Item name="text" label="待审核文本">
              <Input.TextArea rows={6} placeholder="粘贴广告文案、活动规则等" disabled={loading} />
            </Form.Item>
            <Form.Item
              name="url"
              label="网页网址"
              rules={[{ type: 'url', message: '请输入有效的网址（以 http:// 或 https:// 开头）' }]}
            >
              <Input placeholder="https://example.com/page" disabled={loading} />
            </Form.Item>
            <Form.Item name="files" label="附件" valuePropName="fileList" getValueFromEvent={(e) => e?.fileList ?? []}>
              <Upload multiple beforeUpload={() => false} maxCount={5} disabled={loading}>
                <Button icon={<UploadOutlined />} disabled={loading}>
                  选择文件
                </Button>
              </Upload>
            </Form.Item>
            <Form.Item>
              <Button type="primary" htmlType="submit" loading={loading} disabled={loading}>
                提交审核
              </Button>
            </Form.Item>
          </Form>
        </Spin>
      </Card>

      {submitError && (
        <Alert
          type="error"
          showIcon
          style={{ marginTop: 16 }}
          message="提交失败"
          description={submitError}
          closable
          onClose={() => setSubmitError(null)}
        />
      )}

      {result && (
        <Card
          title="审核结果"
          style={{
            marginTop: 24,
            borderColor: high ? '#cf1322' : undefined,
            boxShadow: high ? '0 0 0 1px rgba(207,19,34,0.25)' : undefined,
          }}
        >
          {high && (
            <Alert
              type="error"
              showIcon
              icon={<WarningOutlined />}
              message="高风险"
              description="该内容风险等级为高，发布前请务必人工复核并按建议修改。"
              style={{ marginBottom: 16 }}
            />
          )}
          {Array.isArray(result?.warnings) && result.warnings.length > 0 && (
            <Alert
              type="warning"
              showIcon
              message="提示"
              description={
                <ul style={{ marginBottom: 0, paddingLeft: 20 }}>
                  {result.warnings.map((w) => (
                    <li key={w}>{w}</li>
                  ))}
                </ul>
              }
              style={{ marginBottom: 16 }}
            />
          )}
          <Space wrap style={{ marginBottom: 8 }}>
            <Text>记录 ID：</Text>
            <Text code>{result.query_id}</Text>
            {result.risk_level != null && (
              <Tag color={high ? 'red' : result.risk_level === '中' ? 'orange' : 'green'}>{result.risk_level}</Tag>
            )}
            {result.risk_level_code && (
              <Tag color={high ? 'red' : 'default'}>{String(result.risk_level_code)}</Tag>
            )}
            {result.risk_score != null && <Tag>评分 {result.risk_score}</Tag>}
            {result.keyword_triggered && <Tag color="orange">关键词命中</Tag>}
            {result.requires_review && <Tag color="purple">需人工复核</Tag>}
          </Space>

          {result.summary && (
            <>
              <Divider orientation="left">摘要</Divider>
              <Paragraph>{result.summary}</Paragraph>
            </>
          )}

          {hitClauses.length > 0 && (
            <>
              <Divider orientation="left">命中条款 / 依据</Divider>
              <List
                size="small"
                dataSource={hitClauses}
                renderItem={(item) => <List.Item>{item}</List.Item>}
              />
            </>
          )}

          {showKeywordSection && (
            <>
              <Divider orientation="left">命中关键词</Divider>
              <Space wrap>
                {result.triggered_keywords.map((k) => (
                  <Tag key={k} color="orange">
                    {k}
                  </Tag>
                ))}
              </Space>
            </>
          )}

          {Array.isArray(result.violations) && result.violations.length > 0 && (
            <>
              <Divider orientation="left">违规点</Divider>
              <List
                size="small"
                dataSource={result.violations}
                renderItem={(item) => (
                  <List.Item>
                    <div>
                      <Text strong>{item.description || '（无描述）'}</Text>
                      <div>
                        <Text type="secondary">{item.law_ref || '—'}</Text>
                        {item.severity && <Tag style={{ marginLeft: 8 }}>{item.severity}</Tag>}
                      </div>
                    </div>
                  </List.Item>
                )}
              />
            </>
          )}
          {Array.isArray(result.suggestions) && result.suggestions.length > 0 && (
            <>
              <Divider orientation="left">修改建议</Divider>
              <List size="small" dataSource={result.suggestions} renderItem={(t) => <List.Item>{t}</List.Item>} />
            </>
          )}
          {Array.isArray(result.rag_sources) && result.rag_sources.length > 0 && (
            <>
              <Divider orientation="left">知识库参考</Divider>
              <List size="small" dataSource={result.rag_sources} renderItem={(t) => <List.Item>{t}</List.Item>} />
            </>
          )}
        </Card>
      )}
    </div>
  )
}
