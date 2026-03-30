import { useState } from 'react';
import { Drawer, Form, Input, Upload, Button, message } from 'antd';
import { UploadOutlined } from '@ant-design/icons';
import { adminSkillsApi } from '@/api/modules/admin/skills';
import type { Skill } from '@/api/types';

interface PublishVersionDrawerProps {
  skill: Skill | null;
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}

export default function PublishVersionDrawer({ skill, open, onClose, onSaved }: PublishVersionDrawerProps) {
  const [form] = Form.useForm();
  const [fileList, setFileList] = useState<File[]>([]);
  const [saving, setSaving] = useState(false);

  const handleSubmit = async (values: Record<string, string>) => {
    if (!skill || fileList.length === 0) {
      message.warning('请上传 Skill 包');
      return;
    }
    setSaving(true);
    try {
      await adminSkillsApi.publishVersion(skill.id, values.changelog, fileList[0]);
      message.success('版本发布成功');
      form.resetFields();
      setFileList([]);
      onSaved();
      onClose();
    } catch {
      message.error('发布失败');
    }
    setSaving(false);
  };

  return (
    <Drawer title={`发布新版本 — ${skill?.name}`} open={open} onClose={onClose} width={480}>
      <Form form={form} layout="vertical" onFinish={handleSubmit}>
        <Form.Item label="更新说明" name="changelog" rules={[{ required: true }]}>
          <Input.TextArea rows={3} placeholder="描述本次更新内容..." />
        </Form.Item>
        <Form.Item label="Skill 包（ZIP）" required>
          <Upload.Dragger
            accept=".zip"
            maxCount={1}
            beforeUpload={(file) => {
              setFileList([file]);
              return false;
            }}
            onRemove={() => setFileList([])}
          >
            <p><UploadOutlined style={{ fontSize: 24 }} /></p>
            <p>点击或拖拽上传 ZIP 包</p>
          </Upload.Dragger>
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={saving} block>
          发布
        </Button>
      </Form>
    </Drawer>
  );
}
