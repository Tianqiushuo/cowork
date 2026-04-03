import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Card,
  Table,
  Button,
  Space,
  Tag,
  Image,
  message,
  Popconfirm,
  Drawer,
  Form,
  Input,
  Switch,
} from 'antd';
import { useTranslation } from 'react-i18next';
import { adminTemplatesApi } from '@/api/modules/admin/templates';
import { ApiError } from '@/api/request';
import { loadDeptOrgTreeOnce } from '@/api/modules/user/hrmSysDept';
import { loadTemplateFormDictsOnce } from '@/api/modules/user/sysDict';
import type { Template } from '@/api/types';
import type { ColumnsType } from 'antd/es/table';

const statusColors: Record<string, string> = {
  draft: 'default', published: 'success', offline: 'warning', deleted: 'error',
};

export default function TemplatesList() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [data, setData] = useState<Template[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);
  const [wecomOpen, setWecomOpen] = useState(false);
  const [wecomTplId, setWecomTplId] = useState<number | null>(null);
  const [wecomTplName, setWecomTplName] = useState('');
  const [wecomLoading, setWecomLoading] = useState(false);
  const [wecomForm] = Form.useForm<{
    bot_id: string;
    secret?: string;
    filter_tool_messages: boolean;
    filter_thinking: boolean;
  }>();

  const load = async (p = page) => {
    setLoading(true);
    try {
      const result = await adminTemplatesApi.list(p, 20);
      setData(result.items);
      setTotal(result.total);
    } catch {
      message.error('加载失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, [page]);

  useEffect(() => {
    loadDeptOrgTreeOnce().catch(() => {
      /* 列表页不阻断；编辑页会再依赖缓存/重试 */
    });
    loadTemplateFormDictsOnce().catch(() => {
      /* 同上 */
    });
  }, []);

  const handleDelete = async (id: number) => {
    await adminTemplatesApi.delete(id);
    message.success(t('common.success'));
    load();
  };

  const handleOffline = async (id: number) => {
    await adminTemplatesApi.offline(id);
    message.success(t('common.success'));
    load();
  };

  const openWecom = async (id: number, name: string) => {
    setWecomTplId(id);
    setWecomTplName(name);
    setWecomOpen(true);
    setWecomLoading(true);
    wecomForm.resetFields();
    try {
      const cfg = await adminTemplatesApi.getWecom(id);
      wecomForm.setFieldsValue({
        bot_id: cfg.bot_id ?? '',
        secret: '',
        filter_tool_messages: cfg.filter_tool_messages ?? true,
        filter_thinking: cfg.filter_thinking ?? true,
      });
    } catch {
      message.error('加载企微配置失败');
      setWecomOpen(false);
    } finally {
      setWecomLoading(false);
    }
  };

  const saveWecom = async () => {
    if (wecomTplId == null) return;
    try {
      const v = await wecomForm.validateFields();
      setWecomLoading(true);
      await adminTemplatesApi.putWecom(wecomTplId, {
        bot_id: v.bot_id.trim(),
        secret: v.secret?.trim() || undefined,
        filter_tool_messages: v.filter_tool_messages,
        filter_thinking: v.filter_thinking,
      });
      message.success('已保存');
      setWecomOpen(false);
    } catch (e: unknown) {
      if (e instanceof ApiError) {
        message.error(e.message);
      }
    } finally {
      setWecomLoading(false);
    }
  };

  const columns: ColumnsType<Template> = [
    { title: '模板名称', dataIndex: 'name', key: 'name', ellipsis: true, width: 160 },
    {
      title: '应用分类',
      dataIndex: 'display_category',
      key: 'display_category',
      width: 100,
      render: (_: string | null | undefined, record: Template) =>
        (record.display_category_name && record.display_category_name.trim()) ||
        record.display_category ||
        '—',
    },
    {
      title: '应用标签',
      dataIndex: 'display_tags',
      key: 'display_tags',
      width: 200,
      render: (_: string[] | null | undefined, record: Template) => {
        const tags = record.display_tags_name?.length ? record.display_tags_name : record.display_tags;
        return tags?.length ? (
          <Space size={[0, 4]} wrap>
            {tags.map((x) => (
              <Tag key={x}>{x}</Tag>
            ))}
          </Space>
        ) : (
          '—'
        );
      },
    },
    {
      title: '应用图标',
      key: 'display_icon',
      width: 88,
      align: 'center',
      render: (_: unknown, record: Template) => {
        const url = record.display_icon_url;
        if (!url) return '—';
        return (
          <Image
            src={url}
            alt=""
            width={40}
            height={40}
            style={{ objectFit: 'cover', borderRadius: 4, display: 'block' }}
            preview={false}
          />
        );
      },
    },
    {
      title: t('common.status'),
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s: string) => <Tag color={statusColors[s]}>{s}</Tag>,
    },
    { title: '版本', dataIndex: 'current_version', key: 'version', width: 72, render: (v: number) => `v${v}` },
    {
      title: '创建时间',
      dataIndex: 'created_at',
      key: 'created_at',
      width: 120,
      render: (d: string) => new Date(d).toLocaleDateString(),
    },
    {
      title: t('common.actions'),
      key: 'actions',
      width: 300,
      fixed: 'right',
      render: (_: unknown, record: Template) => (
        <Space>
          <Button size="small" onClick={() => navigate(`/admin/templates/${record.id}/edit`)}>
            {t('common.edit')}
          </Button>
          <Button size="small" onClick={() => openWecom(record.id, record.name)}>
            企微配置
          </Button>
          {record.status === 'published' && (
            <Popconfirm title="确定下线？" onConfirm={() => handleOffline(record.id)}>
              <Button size="small" danger>
                下线
              </Button>
            </Popconfirm>
          )}
          <Popconfirm title="确定删除？" onConfirm={() => handleDelete(record.id)}>
            <Button size="small" danger>
              {t('common.delete')}
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <Card title={t('admin.templates')}>
      <Drawer
        title={`企微配置 — ${wecomTplName}`}
        width={420}
        open={wecomOpen}
        onClose={() => setWecomOpen(false)}
        destroyOnClose
        extra={
          <Space>
            <Button onClick={() => setWecomOpen(false)}>取消</Button>
            <Button type="primary" loading={wecomLoading} onClick={() => void saveWecom()}>
              保存
            </Button>
          </Space>
        }
      >
        <p style={{ marginBottom: 16, color: 'rgba(0,0,0,0.55)', fontSize: 13 }}>
          每个广场模板对应独立企微机器人。保存后将创建/更新 CoPaw 网关 Agent 并下发企微渠道（需平台
          PLATFORM_PUBLIC_BASE 或 IDT_PUBLIC_API_BASE 可被 CoPaw 访问以完成鉴权）。
        </p>
        <Form form={wecomForm} layout="vertical">
          <Form.Item
            name="bot_id"
            label="企微 Bot ID"
            rules={[{ required: true, message: '请输入 Bot ID' }]}
          >
            <Input placeholder="企业微信智能机器人 bot_id" />
          </Form.Item>
          <Form.Item
            name="secret"
            label="企微 Secret"
            extra="留空表示不修改已保存的 Secret（首次必须填写）"
          >
            <Input.Password placeholder="智能机器人 secret" autoComplete="new-password" />
          </Form.Item>
          <Form.Item
            name="filter_tool_messages"
            label="过滤工具过程"
            valuePropName="checked"
            extra="开启后，企微中不展示工具调用与输出（推荐开启）"
          >
            <Switch />
          </Form.Item>
          <Form.Item
            name="filter_thinking"
            label="过滤思考过程"
            valuePropName="checked"
            extra="开启后，企微中不展示模型推理/思考内容（推荐开启）"
          >
            <Switch />
          </Form.Item>
        </Form>
      </Drawer>
      <Table
        rowKey="id"
        columns={columns}
        dataSource={data}
        loading={loading}
        pagination={{ current: page, total, pageSize: 20, onChange: setPage }}
        scroll={{ x: 1280 }}
      />
    </Card>
  );
}
