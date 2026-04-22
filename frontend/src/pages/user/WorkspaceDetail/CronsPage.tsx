import React, { useState, useEffect, useCallback } from 'react';
import {
  Table,
  Button,
  Drawer,
  Form,
  Input,
  InputNumber,
  Select,
  Radio,
  DatePicker,
  TimePicker,
  Checkbox,
  Tabs,
  message,
  Tag,
  Badge,
  Popconfirm,
  Space,
  List,
  Card,
  Descriptions,
} from 'antd';
import { PlusOutlined } from '@ant-design/icons';
import { useOutletContext } from 'react-router-dom';
import { useIsMobile } from '@/hooks/useIsMobile';
import { workspaceCronsApi } from '../../../api/modules/user/workspaceCrons';
import { workspacesApi } from '../../../api/modules/user/workspaces';
import type { ScheduledTask, CreateScheduledTask, Session } from '../../../api/types';
import dayjs from 'dayjs';

const WEEKDAY_OPTIONS = [
  { label: '周一', value: 1 },
  { label: '周二', value: 2 },
  { label: '周三', value: 3 },
  { label: '周四', value: 4 },
  { label: '周五', value: 5 },
  { label: '周六', value: 6 },
  { label: '周日', value: 7 },
];

function renderScheduleType(type: string) {
  const map: Record<string, string> = {
    once: '单次', daily: '每天', weekly: '每周', monthly: '每月', interval: '按间隔',
  };
  return <Tag>{map[type] || type}</Tag>;
}

function renderSource(source: string) {
  const map: Record<string, React.ReactNode> = {
    ui: <Tag color="blue">手动创建</Tag>,
    skill: <Tag color="green">AI创建</Tag>,
    api: <Tag color="cyan">API</Tag>,
  };
  return map[source] ?? <Tag>{source}</Tag>;
}

function renderTaskStatus(status: string) {
  const map: Record<string, React.ReactNode> = {
    active: <Badge status="success" text="运行中" />,
    paused: <Badge status="warning" text="已暂停" />,
    completed: <Badge status="default" text="已完成" />,
  };
  return map[status] ?? status;
}

function renderLastRunStatus(status: string | null) {
  if (!status) return '-';
  return status === 'success' ? <Tag color="green">成功</Tag> : <Tag color="red">失败</Tag>;
}

interface WorkspaceContext {
  workspaceId: number;
  workspace: any;
}

const CronsPage: React.FC = () => {
  const { workspaceId } = useOutletContext<WorkspaceContext>();
  const isMobile = useIsMobile();
  const [tasks, setTasks] = useState<ScheduledTask[]>([]);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [loading, setLoading] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editingTask, setEditingTask] = useState<ScheduledTask | null>(null);
  const [form] = Form.useForm();

  const loadTasks = useCallback(async () => {
    setLoading(true);
    try {
      const data = await workspaceCronsApi.list(workspaceId);
      setTasks(data);
    } catch (error: any) {
      message.error(error.message || '加载失败');
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  const loadSessions = useCallback(async () => {
    try {
      const data = await workspacesApi.listSessions(workspaceId);
      setSessions(data);
    } catch (error: any) {
      message.error('加载会话列表失败');
    }
  }, [workspaceId]);

  useEffect(() => {
    loadTasks();
    loadSessions();
  }, [loadTasks, loadSessions]);

  const setTabDefaults = (key: string) => {
    if (key === 'daily') {
      form.setFieldsValue({ weekdays: [1, 2, 3, 4, 5] });
    } else if (key === 'weekly') {
      form.setFieldsValue({ weekday: 1 });
    } else if (key === 'monthly') {
      form.setFieldsValue({ day_option: 'first' });
    } else if (key === 'interval') {
      form.setFieldsValue({ weekdays: [1, 2, 3, 4, 5] });
    }
  };

  const handleCreate = () => {
    setEditingTask(null);
    form.resetFields();
    form.setFieldsValue({ schedule_type: 'daily' });
    setTabDefaults('daily');
    setDrawerOpen(true);
  };

  const handleEdit = (task: ScheduledTask) => {
    setEditingTask(task);
    form.resetFields();
    const config = task.schedule_config as any;
    const base: any = {
      task_name: task.task_name,
      target_session_id: task.target_session_id,
      task_description: task.task_description,
      schedule_type: task.schedule_type,
    };
    if (task.schedule_type === 'once') {
      form.setFieldsValue({ ...base, datetime: dayjs(config.datetime) });
    } else if (task.schedule_type === 'daily') {
      form.setFieldsValue({ ...base, time: dayjs(config.time, 'HH:mm'), weekdays: config.weekdays });
    } else if (task.schedule_type === 'weekly') {
      form.setFieldsValue({ ...base, weekday: config.weekday, time: dayjs(config.time, 'HH:mm') });
    } else if (task.schedule_type === 'monthly') {
      form.setFieldsValue({ ...base, day_option: config.day_option, time: dayjs(config.time, 'HH:mm') });
    } else if (task.schedule_type === 'interval') {
      form.setFieldsValue({ ...base, interval_hours: config.interval_hours, weekdays: config.weekdays });
    }
    setDrawerOpen(true);
  };

  const handleTabChange = (key: string) => {
    const common = form.getFieldsValue(['task_name', 'target_session_id', 'task_description']);
    form.resetFields();
    form.setFieldsValue({ ...common, schedule_type: key });
    setTabDefaults(key);
  };

  const handleSave = async () => {
    try {
      const values = await form.validateFields();
      const scheduleType = values.schedule_type;
      let scheduleConfig: any = {};

      if (scheduleType === 'once') {
        scheduleConfig = { datetime: values.datetime.toISOString() };
      } else if (scheduleType === 'daily') {
        scheduleConfig = { time: values.time.format('HH:mm'), weekdays: values.weekdays };
      } else if (scheduleType === 'weekly') {
        scheduleConfig = { weekday: values.weekday, time: values.time.format('HH:mm') };
      } else if (scheduleType === 'monthly') {
        scheduleConfig = { day_option: values.day_option, time: values.time.format('HH:mm') };
      } else if (scheduleType === 'interval') {
        scheduleConfig = { interval_hours: values.interval_hours, weekdays: values.weekdays };
      }

      const payload: CreateScheduledTask = {
        task_name: values.task_name,
        task_description: values.task_description,
        target_session_id: values.target_session_id,
        schedule_type: scheduleType,
        schedule_config: scheduleConfig,
      };

      if (editingTask) {
        await workspaceCronsApi.update(workspaceId, editingTask.id, payload);
        message.success('更新成功');
      } else {
        await workspaceCronsApi.create(workspaceId, payload);
        message.success('创建成功');
      }
      setDrawerOpen(false);
      loadTasks();
    } catch (error: any) {
      message.error(error.message || '保存失败');
    }
  };

  const handleDelete = async (taskId: number) => {
    try {
      await workspaceCronsApi.delete(workspaceId, taskId);
      message.success('删除成功');
      loadTasks();
    } catch (error: any) {
      message.error(error.message || '删除失败');
    }
  };

  const handlePause = async (taskId: number) => {
    try {
      await workspaceCronsApi.pause(workspaceId, taskId);
      message.success('已暂停');
      loadTasks();
    } catch (error: any) {
      message.error(error.message || '操作失败');
    }
  };

  const handleResume = async (taskId: number) => {
    try {
      await workspaceCronsApi.resume(workspaceId, taskId);
      message.success('已恢复');
      loadTasks();
    } catch (error: any) {
      message.error(error.message || '操作失败');
    }
  };

  const handleTrigger = async (taskId: number) => {
    try {
      await workspaceCronsApi.trigger(workspaceId, taskId);
      message.success('已触发执行');
    } catch (error: any) {
      message.error(error.message || '触发失败');
    }
  };

  const actionButtons = (record: ScheduledTask) => (
    <Space wrap size="small">
      <Button size="small" onClick={() => handleEdit(record)}>编辑</Button>
      {record.status === 'active' && (
        <Button size="small" onClick={() => handlePause(record.id)}>暂停</Button>
      )}
      {record.status === 'paused' && (
        <Button size="small" onClick={() => handleResume(record.id)}>恢复</Button>
      )}
      <Button size="small" onClick={() => handleTrigger(record.id)}>任务测试</Button>
      <Popconfirm title="确认删除？" onConfirm={() => handleDelete(record.id)}>
        <Button size="small" danger>删除</Button>
      </Popconfirm>
    </Space>
  );

  const columns = [
    { title: '任务名称', dataIndex: 'task_name', key: 'task_name', ellipsis: true },
    {
      title: '调度类型',
      dataIndex: 'schedule_type',
      key: 'schedule_type',
      render: (type: string) => renderScheduleType(type),
    },
    {
      title: '来源',
      dataIndex: 'source',
      key: 'source',
      render: (source: string) => renderSource(source),
    },
    {
      title: '下次执行',
      dataIndex: 'next_run_at',
      key: 'next_run_at',
      render: (time: string | null) => (time ? dayjs(time).format('YYYY-MM-DD HH:mm') : '-'),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      render: (status: string) => renderTaskStatus(status),
    },
    {
      title: '上次结果',
      dataIndex: 'last_run_status',
      key: 'last_run_status',
      render: (status: string | null) => renderLastRunStatus(status),
    },
    {
      title: '操作',
      key: 'action',
      width: 320,
      render: (_: unknown, record: ScheduledTask) => actionButtons(record),
    },
  ];

  const scheduleType = Form.useWatch('schedule_type', form);

  return (
    <div style={{ padding: isMobile ? 16 : 24 }}>
      <div
        style={{
          marginBottom: 16,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: 12,
        }}
      >
        <h2 style={{ margin: 0 }}>定时任务</h2>
        <Button type="primary" icon={<PlusOutlined />} onClick={handleCreate}>添加</Button>
      </div>
      {isMobile ? (
        <List
          loading={loading}
          dataSource={tasks}
          locale={{ emptyText: '暂无定时任务' }}
          renderItem={(record) => (
            <List.Item key={record.id} style={{ padding: 0, marginBottom: 12, border: 'none' }}>
              <Card size="small" style={{ width: '100%' }} styles={{ body: { padding: '12px 14px' } }}>
                <div style={{ fontWeight: 600, fontSize: 15, marginBottom: 10, wordBreak: 'break-word' }}>
                  {record.task_name}
                </div>
                <Descriptions
                  column={1}
                  size="small"
                  colon={false}
                  labelStyle={{ width: 88, paddingBottom: 4, verticalAlign: 'top', color: 'var(--ant-color-text-secondary, rgba(0,0,0,0.65))' }}
                  contentStyle={{ paddingBottom: 4, wordBreak: 'break-word' }}
                >
                  <Descriptions.Item label="调度类型">{renderScheduleType(record.schedule_type)}</Descriptions.Item>
                  <Descriptions.Item label="来源">{renderSource(record.source)}</Descriptions.Item>
                  <Descriptions.Item label="下次执行">{record.next_run_at ? dayjs(record.next_run_at).format('YYYY-MM-DD HH:mm') : '-'}</Descriptions.Item>
                  <Descriptions.Item label="状态">{renderTaskStatus(record.status)}</Descriptions.Item>
                  <Descriptions.Item label="上次结果">{renderLastRunStatus(record.last_run_status)}</Descriptions.Item>
                </Descriptions>
                <div style={{ marginTop: 12 }}>{actionButtons(record)}</div>
              </Card>
            </List.Item>
          )}
        />
      ) : (
        <Table columns={columns} dataSource={tasks} loading={loading} rowKey="id" scroll={{ x: 1100 }} />
      )}

      <Drawer
        title={editingTask ? '编辑任务' : '新建任务'}
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        width={isMobile ? '100%' : 600}
        styles={isMobile ? { body: { paddingBottom: 24 } } : undefined}
      >
        <Form form={form} layout="vertical">
          <Form.Item name="task_name" label="任务名称" rules={[{ required: true }]}>
            <Input placeholder="输入任务名称" />
          </Form.Item>
          <Form.Item name="target_session_id" label="结果输出" rules={[{ required: true }]}>
            <Select placeholder="选择会话">
              {sessions.map(s => (
                <Select.Option key={s.id} value={s.id}>
                  {s.title || `会话 ${s.id}`} ({s.session_source_type})
                </Select.Option>
              ))}
            </Select>
          </Form.Item>
          <Form.Item name="task_description" label="任务描述" rules={[{ required: true }]}>
            <Input.TextArea rows={8} placeholder="输入任务描述" />
          </Form.Item>

          <Form.Item name="schedule_type" hidden><Input /></Form.Item>
          <Form.Item label="定时规则" required>
            <Tabs
              activeKey={scheduleType || 'daily'}
              onChange={handleTabChange}
              items={[
                { key: 'once', label: '单次' },
                { key: 'daily', label: '每天' },
                { key: 'weekly', label: '每周' },
                { key: 'monthly', label: '每月' },
                { key: 'interval', label: '按间隔' },
              ]}
            />
          </Form.Item>

          {scheduleType === 'once' && (
            <Form.Item name="datetime" label="单次执行时间" rules={[{ required: true }]}>
              <DatePicker showTime format="YYYY-MM-DD HH:mm" style={{ width: '100%' }} />
            </Form.Item>
          )}

          {scheduleType === 'daily' && (
            <>
              <Form.Item name="time" label="每天执行时间" rules={[{ required: true }]}>
                <TimePicker format="HH:mm" style={{ width: '100%' }} />
              </Form.Item>
              <Form.Item name="weekdays" label="工作日" rules={[{ required: true }]}>
                <Checkbox.Group options={WEEKDAY_OPTIONS} />
              </Form.Item>
            </>
          )}

          {scheduleType === 'weekly' && (
            <>
              <Form.Item name="weekday" label="执行日期" rules={[{ required: true }]}>
                <Radio.Group>
                  {WEEKDAY_OPTIONS.map(o => <Radio key={o.value} value={o.value}>{o.label}</Radio>)}
                </Radio.Group>
              </Form.Item>
              <Form.Item name="time" label="执行时间" rules={[{ required: true }]}>
                <TimePicker format="HH:mm" style={{ width: '100%' }} />
              </Form.Item>
            </>
          )}

          {scheduleType === 'monthly' && (
            <>
              <Form.Item name="day_option" label="执行日期" rules={[{ required: true }]}>
                <Radio.Group>
                  <Radio value="first">每月第一天</Radio>
                  <Radio value="mid">每月15日</Radio>
                  <Radio value="last">每月最后一天</Radio>
                </Radio.Group>
              </Form.Item>
              <Form.Item name="time" label="执行时间" rules={[{ required: true }]}>
                <TimePicker format="HH:mm" style={{ width: '100%' }} />
              </Form.Item>
            </>
          )}

          {scheduleType === 'interval' && (
            <>
              <Form.Item name="interval_hours" label="间隔（小时）" rules={[{ required: true }]}>
                <InputNumber min={1} placeholder="输入小时数" style={{ width: '100%' }} />
              </Form.Item>
              <Form.Item name="weekdays" label="工作日" rules={[{ required: true }]}>
                <Checkbox.Group options={WEEKDAY_OPTIONS} />
              </Form.Item>
            </>
          )}
        </Form>
        <div style={{ marginTop: 16, display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <Button onClick={() => setDrawerOpen(false)}>取消</Button>
          <Button type="primary" onClick={handleSave}>保存</Button>
        </div>
      </Drawer>
    </div>
  );
};

export default CronsPage;
