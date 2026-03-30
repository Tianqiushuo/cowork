import { useState, useEffect, useCallback, useRef } from 'react';
import { Button, Modal, Form, Input, message, Spin } from 'antd';
import { PlusOutlined, UploadOutlined } from '@ant-design/icons';
import { adminSkillsApi } from '@/api/modules/admin/skills';
import SkillCard from '@/components/SkillCard';
import SkillDetailDrawer from '@/components/SkillDetailDrawer';
import SkillEmptyState from '@/components/SkillEmptyState';
import PublishVersionDrawer from './PublishVersionDrawer';
import type { Skill } from '@/api/types';
import './index.css';

export default function SkillsPage() {
  const [skills, setSkills] = useState<Skill[]>([]);
  const [loading, setLoading] = useState(true);
  const [createOpen, setCreateOpen] = useState(false);
  const [detailOpen, setDetailOpen] = useState(false);
  const [versionDrawerOpen, setVersionDrawerOpen] = useState(false);
  const [selectedSkill, setSelectedSkill] = useState<Skill | null>(null);
  const [createForm] = Form.useForm();
  const uploadInputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setSkills(await adminSkillsApi.list());
    } catch {
      message.error('加载失败');
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleCreate = async (values: Record<string, unknown>) => {
    try {
      await adminSkillsApi.create(values);
      message.success('Skill 已创建');
      setCreateOpen(false);
      createForm.resetFields();
      load();
    } catch {
      message.error('创建失败');
    }
  };

  const handleDelete = async (skill: Skill) => {
    Modal.confirm({
      title: '确定删除该 Skill？',
      content: '删除后，已安装此 Skill 的工作区将自动解除绑定',
      okText: '删除',
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await adminSkillsApi.delete(skill.id);
          message.success('已删除');
          load();
        } catch {
          message.error('删除失败');
        }
      },
    });
  };

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const result = await adminSkillsApi.uploadZip(file);
      message.success(`上传成功: ${result.name}`);
      await load();
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '上传失败');
      console.error('Upload error:', err);
    }
    if (uploadInputRef.current) uploadInputRef.current.value = '';
  };

  if (loading) return <Spin size="large" style={{ display: 'block', margin: '100px auto' }} />;

  return (
    <div className="skills-page">
      <div className="page-header">
        <div>
          <h1 className="page-title">全局 Skill 管理</h1>
          <p className="page-description">管理企业级 Skill，员工可在个人实例中安装使用</p>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <Button icon={<UploadOutlined />} onClick={() => uploadInputRef.current?.click()}>
            上传 Skill
          </Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
            创建 Skill
          </Button>
        </div>
      </div>

      <input
        ref={uploadInputRef}
        type="file"
        accept=".zip"
        style={{ display: 'none' }}
        onChange={handleUpload}
      />

      {skills.length === 0 ? (
        <SkillEmptyState onAction={() => setCreateOpen(true)} actionText="创建第一个 Skill" />
      ) : (
        <div className="skills-grid">
          {skills.map((skill) => (
            <SkillCard
              key={skill.id}
              name={skill.name}
              description={skill.description}
              status={skill.status as 'active' | 'disabled'}
              version={skill.current_version}
              ownerTag={{ label: '全局', color: '#615ced', bg: 'rgba(97,92,237,0.1)' }}
              onClick={() => {
                setSelectedSkill(skill);
                setDetailOpen(true);
              }}
              actions={
                <>
                  <Button
                    type="link"
                    size="small"
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedSkill(skill);
                      setVersionDrawerOpen(true);
                    }}
                  >
                    版本更新
                  </Button>
                  <Button
                    type="link"
                    size="small"
                    danger
                    onClick={(e) => {
                      e.stopPropagation();
                      handleDelete(skill);
                    }}
                  >
                    删除
                  </Button>
                </>
              }
            />
          ))}
        </div>
      )}

      <Modal
        title="创建全局 Skill"
        open={createOpen}
        onCancel={() => setCreateOpen(false)}
        onOk={() => createForm.submit()}
        okText="创建"
      >
        <Form form={createForm} layout="vertical" onFinish={handleCreate} style={{ marginTop: 16 }}>
          <Form.Item label="Skill 名称" name="name" rules={[{ required: true }]}>
            <Input placeholder="excel-processor" />
          </Form.Item>
          <Form.Item label="描述" name="description">
            <Input.TextArea rows={2} placeholder="Skill 功能描述..." />
          </Form.Item>
        </Form>
      </Modal>

      <SkillDetailDrawer
        open={detailOpen}
        onClose={() => {
          setDetailOpen(false);
          setSelectedSkill(null);
        }}
        title={selectedSkill?.name || ''}
        description={selectedSkill?.description}
        version={selectedSkill?.current_version}
      />

      <PublishVersionDrawer
        skill={selectedSkill}
        open={versionDrawerOpen}
        onClose={() => {
          setVersionDrawerOpen(false);
          setSelectedSkill(null);
        }}
        onSaved={load}
      />
    </div>
  );
}
