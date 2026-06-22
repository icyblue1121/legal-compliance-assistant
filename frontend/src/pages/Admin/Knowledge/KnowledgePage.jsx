import React, { useEffect, useState } from 'react'
import {
  Card,
  Select,
  Upload,
  Button,
  Table,
  message,
  Typography,
  Space,
  Tooltip,
  Tag,
  Modal,
  Form,
  InputNumber,
  Switch,
  Alert,
} from 'antd'
import { InfoCircleOutlined, SettingOutlined, UploadOutlined } from '@ant-design/icons'
import { api } from '../../../utils/api'

const { Paragraph } = Typography

const CHUNK_MODE_OPTIONS = [
  {
    value: 'semantic',
    label: '语义切片',
    help: '按句子语义相似度自动分段，适合法规、说明书、长篇连续文本。',
  },
  {
    value: 'markdown',
    label: 'Markdown 标题切片',
    help: '优先按 #/## 主章节分段，并保留 ### 子标题上下文，适合审核清单、规则手册、SOP、FAQ。',
  },
  {
    value: 'char',
    label: '固定长度切片',
    help: '按配置的字符长度和重叠长度切片，适合结构不稳定或标题质量较差的文本。',
  },
]

function defaultChunkMode(row) {
  if (row?.chunk_mode) return row.chunk_mode
  return row?.file_type === 'md' ? 'markdown' : 'semantic'
}

function defaultChunkParams(row) {
  const params = row?.chunk_params || {}
  return {
    chunk_size: params.chunk_size ?? 800,
    chunk_overlap: params.chunk_overlap ?? 100,
    semantic_threshold: params.semantic_threshold ?? 0.78,
    min_chars: params.min_chars ?? 300,
    max_chars: params.max_chars ?? 1200,
    overlap_sentences: params.overlap_sentences ?? 1,
  }
}

function modeLabelWithHelp(option) {
  return (
    <Space size={6}>
      <span>{option.label}</span>
      <Tooltip title={option.help}>
        <InfoCircleOutlined style={{ color: '#8c8c8c' }} />
      </Tooltip>
    </Space>
  )
}

export default function KnowledgePage() {
  const [projects, setProjects] = useState([])
  const [projectId, setProjectId] = useState()
  const [files, setFiles] = useState([])
  const [indexingIds, setIndexingIds] = useState({})
  const [configFile, setConfigFile] = useState(null)
  const [configOpen, setConfigOpen] = useState(false)
  const [configSubmitting, setConfigSubmitting] = useState(false)
  const [loading, setLoading] = useState(false)
  const [form] = Form.useForm()
  const selectedMode = Form.useWatch('chunk_mode', form)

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
      .then((res) => {
        const rows = res.data || []
        setFiles(rows)
      })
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
        const res = await api.post(`/admin/knowledge/${projectId}/upload`, fd)
        const uploaded = (res.data || []).find((item) => item.id)
        message.success('已上传，请配置切片方式和参数')
        onSuccess()
        loadFiles()
        if (uploaded) {
          openConfigModal({
            id: uploaded.id,
            filename: uploaded.filename || file.name,
            file_type: file.name?.split('.').pop()?.toLowerCase(),
            status: uploaded.status,
          })
        }
      } catch (e) {
        message.error(e.response?.data?.detail || '上传失败')
        onError(e)
      }
    },
  }

  const openConfigModal = (row) => {
    setConfigFile(row)
    form.setFieldsValue({
      chunk_mode: defaultChunkMode(row),
      full_inject: !!row?.full_inject,
      ...defaultChunkParams(row),
    })
    setConfigOpen(true)
  }

  const closeConfigModal = () => {
    setConfigOpen(false)
    setConfigFile(null)
    form.resetFields()
  }

  const startIndex = async (row, values) => {
    const chunkMode = values.chunk_mode
    const chunkParams = {
      chunk_size: values.chunk_size,
      chunk_overlap: values.chunk_overlap,
      semantic_threshold: values.semantic_threshold,
      min_chars: values.min_chars,
      max_chars: values.max_chars,
      overlap_sentences: values.overlap_sentences,
    }
    setIndexingIds((prev) => ({ ...prev, [row.id]: true }))
    setConfigSubmitting(true)
    try {
      await api.post(`/admin/knowledge/${projectId}/reindex/${row.id}`, {
        chunk_mode: chunkMode,
        chunk_params: chunkParams,
        full_inject: !!values.full_inject,
      })
      message.success('已提交索引任务')
      closeConfigModal()
      loadFiles()
    } catch (e) {
      message.error(e.response?.data?.detail || '提交索引失败')
    } finally {
      setIndexingIds((prev) => ({ ...prev, [row.id]: false }))
      setConfigSubmitting(false)
    }
  }

  const handleConfigOk = async () => {
    if (!configFile) return
    const values = await form.validateFields()
    await startIndex(configFile, values)
  }

  const columns = [
    { title: '文件名', dataIndex: 'filename', key: 'filename' },
    { title: '类型', dataIndex: 'file_type', key: 'ft' },
    { title: '大小', dataIndex: 'file_size', key: 'sz' },
    { title: '切片方式', dataIndex: 'chunk_mode', key: 'chunk_mode', render: (mode) => mode || '未配置' },
    { title: '分块', dataIndex: 'chunk_count', key: 'cc' },
    {
      title: '注入方式',
      dataIndex: 'full_inject',
      key: 'fi',
      render: (full) =>
        full ? <Tag color="purple">整份注入</Tag> : <Tag>top-k 检索</Tag>,
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'st',
      render: (status) => {
        const color = status === 'indexed' ? 'green' : status === 'failed' ? 'red' : status === 'indexing' ? 'blue' : 'default'
        return <Tag color={color}>{status}</Tag>
      },
    },
    { title: '上传时间', dataIndex: 'uploaded_at', key: 'up' },
    {
      title: '操作',
      key: 'actions',
      render: (_, row) => (
        <Button
          type="link"
          icon={<SettingOutlined />}
          loading={!!indexingIds[row.id] || row.status === 'indexing'}
          onClick={() => openConfigModal(row)}
        >
          {row.status === 'indexed' ? '重新配置并索引' : '配置并索引'}
        </Button>
      ),
    },
  ]

  return (
    <div>
      <Paragraph type="secondary">知识库管理（仅超级管理员）。上传后选择每个文件的切片方式，确认后再开始索引。</Paragraph>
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
      <Modal
        title="配置切片方式"
        open={configOpen}
        okText="确认并开始切片"
        cancelText="取消"
        confirmLoading={configSubmitting}
        onOk={handleConfigOk}
        onCancel={closeConfigModal}
        destroyOnClose
      >
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message={configFile?.filename || '知识库文件'}
          description="取消后文件会保留在未索引状态，可稍后从列表中重新配置并开始切片。"
        />
        <Form form={form} layout="vertical">
          <Form.Item
            name="chunk_mode"
            label={
              <Space size={6}>
                <span>切片方式</span>
                <Tooltip title="选择后只影响当前文件。确认后系统会保存本文件的策略和参数，并开始索引。">
                  <InfoCircleOutlined style={{ color: '#8c8c8c' }} />
                </Tooltip>
              </Space>
            }
            rules={[{ required: true, message: '请选择切片方式' }]}
          >
            <Select
              options={CHUNK_MODE_OPTIONS.map((item) => ({
                value: item.value,
                label: modeLabelWithHelp(item),
              }))}
            />
          </Form.Item>

          <Form.Item
            name="full_inject"
            valuePropName="checked"
            label={
              <Space size={6}>
                <span>整份注入审核 prompt</span>
                <Tooltip title="开启后该文件整份注入审核 prompt，不走 top-k 相似度检索。适合审核清单/合规基线，确保每条强制项都被核对、不被检索遗漏。仍会按上面设置切片用于其它检索场景。">
                  <InfoCircleOutlined style={{ color: '#8c8c8c' }} />
                </Tooltip>
              </Space>
            }
          >
            <Switch />
          </Form.Item>

          {selectedMode === 'char' ? (
            <Space style={{ display: 'flex' }} align="start">
              <Form.Item
                name="chunk_size"
                label={
                  <Tooltip title="每个片段的目标字符数。值越大，上下文越完整；值越小，检索越精细。">
                    固定切片长度
                  </Tooltip>
                }
                rules={[{ required: true, message: '请输入固定切片长度' }]}
              >
                <InputNumber min={100} max={4000} step={50} />
              </Form.Item>
              <Form.Item
                name="chunk_overlap"
                label={
                  <Tooltip title="相邻片段重复保留的字符数，用于减少上下文断裂；必须小于固定切片长度。">
                    固定切片重叠
                  </Tooltip>
                }
                dependencies={['chunk_size']}
                rules={[
                  { required: true, message: '请输入重叠长度' },
                  ({ getFieldValue }) => ({
                    validator(_, value) {
                      const chunkSize = getFieldValue('chunk_size')
                      if (value == null || chunkSize == null || value < chunkSize) return Promise.resolve()
                      return Promise.reject(new Error('重叠长度必须小于固定切片长度'))
                    },
                  }),
                ]}
              >
                <InputNumber min={0} max={1000} step={10} />
              </Form.Item>
            </Space>
          ) : (
            <>
              <Space style={{ display: 'flex' }} align="start">
                <Form.Item
                  name="min_chars"
                  label={
                    <Tooltip title="结构/语义切片生成新片段前希望已有的最小字符数，避免片段过短。">
                      最小长度
                    </Tooltip>
                  }
                  rules={[{ required: true, message: '请输入最小长度' }]}
                >
                  <InputNumber min={50} max={4000} step={50} />
                </Form.Item>
                <Form.Item
                  name="max_chars"
                  label={
                    <Tooltip title="结构/语义切片的目标最大字符数，超过后会倾向切开。">
                      最大长度
                    </Tooltip>
                  }
                  dependencies={['min_chars']}
                  rules={[
                    { required: true, message: '请输入最大长度' },
                    ({ getFieldValue }) => ({
                      validator(_, value) {
                        const minChars = getFieldValue('min_chars')
                        if (value == null || minChars == null || value >= minChars) return Promise.resolve()
                        return Promise.reject(new Error('最大长度不能小于最小长度'))
                      },
                    }),
                  ]}
                >
                  <InputNumber min={100} max={8000} step={50} />
                </Form.Item>
              </Space>
              {selectedMode === 'semantic' && (
                <Space style={{ display: 'flex' }} align="start">
                  <Form.Item
                    name="semantic_threshold"
                    label={
                      <Tooltip title="相邻句子相似度低于该值会倾向切开。值越高，越容易切得更碎。">
                        语义相似度阈值
                      </Tooltip>
                    }
                    rules={[{ required: true, message: '请输入语义相似度阈值' }]}
                  >
                    <InputNumber min={0.1} max={0.99} step={0.01} />
                  </Form.Item>
                  <Form.Item
                    name="overlap_sentences"
                    label={
                      <Tooltip title="语义切片时，相邻片段保留的上一片末尾句子数。">
                        重叠句数
                      </Tooltip>
                    }
                    rules={[{ required: true, message: '请输入重叠句数' }]}
                  >
                    <InputNumber min={0} max={10} step={1} />
                  </Form.Item>
                </Space>
              )}
            </>
          )}
        </Form>
      </Modal>
    </div>
  )
}
