import React, { useEffect, useState } from 'react'
import { Form, Input, Button, message, Typography, Card } from 'antd'
import { api } from '../../../utils/api'

const { Paragraph } = Typography

export default function ConfigPage() {
  const [form] = Form.useForm()
  const [schema, setSchema] = useState({})
  const [initialValues, setInitialValues] = useState({})
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    api
      .get('/admin/config')
      .then((res) => {
        const nextSchema = res.data.schema || {}
        const vals = res.data.configs || {}
        const safeVals = { ...vals }
        Object.keys(nextSchema).forEach((k) => {
          if (nextSchema[k]?.secret) safeVals[k] = ''
        })
        setSchema(nextSchema)
        setInitialValues(vals)
        form.setFieldsValue(safeVals)
      })
      .catch(() => message.error('加载配置失败（需超级管理员）'))
  }, [form])

  const onFinish = async (values) => {
    const updates = {}
    Object.keys(schema).forEach((k) => {
      const isSecret = !!schema[k]?.secret
      const val = values[k]
      const prev = initialValues[k]

      if (isSecret) {
        // 敏感字段：空值表示不修改；防止把脱敏值再次提交
        if (!val || !String(val).trim()) return
        if (String(val).includes('***')) return
        updates[k] = String(val)
        return
      }

      if (val !== prev) {
        updates[k] = val ?? ''
      }
    })

    if (Object.keys(updates).length === 0) {
      message.info('没有需要保存的变更')
      return
    }

    setLoading(true)
    try {
      await api.put('/admin/config', { updates })
      message.success('已保存')

      // 重新拉取最新配置，保持页面状态一致
      const res = await api.get('/admin/config')
      const nextSchema = res.data.schema || {}
      const vals = res.data.configs || {}
      const safeVals = { ...vals }
      Object.keys(nextSchema).forEach((k) => {
        if (nextSchema[k]?.secret) safeVals[k] = ''
      })
      setSchema(nextSchema)
      setInitialValues(vals)
      form.setFieldsValue(safeVals)
    } catch (e) {
      message.error(e.response?.data?.detail || '保存失败')
    } finally {
      setLoading(false)
    }
  }

  const keys = Object.keys(schema)

  return (
    <div>
      <Paragraph type="secondary">系统配置（仅超级管理员）。敏感字段展示为脱敏值，留空可不修改。</Paragraph>
      <Card>
        <Form form={form} layout="vertical" onFinish={onFinish}>
          {keys.map((k) => (
            <Form.Item key={k} name={k} label={k}>
              <Input
                placeholder={
                  schema[k]?.secret
                    ? '已设置则留空；仅在需要更换时输入新值'
                    : schema[k]?.default
                }
              />
            </Form.Item>
          ))}
          <Button type="primary" htmlType="submit" loading={loading}>
            保存
          </Button>
        </Form>
      </Card>
    </div>
  )
}
