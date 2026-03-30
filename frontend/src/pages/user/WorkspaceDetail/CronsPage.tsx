import React, { useState, useEffect, useCallback } from 'react';
import { Table, Button, Drawer, Form, Input, Select, Radio, DatePicker, TimePicker, Checkbox, message, Tag, Badge, Popconfirm, Space } from 'antd';
import { PlusOutlined, ClockCircleOutlined } from '@ant-design/icons';
import { useOutletContext } from 'react-router-dom';
import { workspaceCronsApi } from '../../../api/modules/user/workspaceCrons';
import { workspacesApi } from '../../../api/modules/user/workspaces';
import type { ScheduledTask, CreateScheduledTask, Session } from '../../../api/types';
import dayjs from 'dayjs';

interface WorkspaceContext {
  workspaceId: number;
  workspace: any;
}

const CronsPage: React.FC = () => {
  const { workspaceId } = useOutletContext<WorkspaceContext>();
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

  const handleCreate = () => {
    setEditingTask(null);
    form.resetFields();
    form.setFieldsValue({ schedule_type: 'daily', schedule_config: { weekdays: [1, 2, 3, 4, 5] } });
    setDrawerOpen(true);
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

  const columns = [
    { title: '任务名称', dataIndex: 'task_name', key: 'task_name' },
    {
      title: '调度类型',
      dataIndex: 'schedule_type',
      key: 'schedule_type',
      render: (type: string) => {
        const map: any = { once: '单次', daily: '每天', interval: '按间隔' };
        return <Tag>{map[type] || type}</Tag>;
      },
    },
    {
      title: '来源',
      dataIndex: 'source',
      key: 'source',
      render: (source: string) => {
        const map: any = {
          ui: <Tag color="blue">手动创建</Tag>,
          skill: <Tag color="green">AI创建</Tag>,
          api: <Tag color="cyan">API</Tag>,
        };
        return map[source] || <Tag>{source}</Tag>;
      },
    },
    {
      title: '下次执行',
      dataIndex: 'next_run_at',
      key: 'next_run_at',
      render: (time: string | null) => time ? dayjs(time).format('YYYY-MM-DD HH:mm') : '-',
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      render: (status: string) => {
        const map: any = {
          active: <Badge status="success" text="运行中" />,
          paused: <Badge status="warning" text="已暂停" />,
          completed: <Badge status="default" text="已完成" />,
        };
        return map[status] || status;
      },
    },
    {
      title: '上次结果',
      dataIndex: 'last_run_status',
      key: 'last_run_status',
      render: (status: string | null) => {
        if (!status) return '-';
        return status === 'success' ? <Tag color="green">成功</Tag> : <Tag color="red">失败</Tag>;
      },
    },
    {
      title: '操作',
      key: 'action',
      render: (_: any, record: ScheduledTask) => (
        <Space>
          {record.status === 'active' && <Button size="small" onClick={() => handlePause(record.id)}>暂停</Button>}
          {record.status === 'paused' && <Button size="small" onClick={() => handleResume(record.id)}>恢复</Button>}
          <Button size="small" onClick={() => handleTrigger(record.id)}>任务测试</Button>
          <Popconfirm title="确认删除？" onConfirm={() => handleDelete(record.id)}>
            <Button size="small" danger>删除</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const scheduleType = Form.useWatch('schedule_type', form);

  return (
    <div style={{ padding: 24 }}>
      <div style={{ marginBottom: 16, display: 'flex', justifyContent: 'space-between' }}>
        <h2>定时任务</h2>
        <Button type="primary" icon={<PlusOutlined />} onClick={handleCreate}>添加</Button>
      </div>
      <Table columns={columns} dataSource={tasks} loading={loading} rowKey="id" />

      <Drawer title={editingTask ? '编辑任务' : '新建任务'} open={drawerOpen} onClose={() => setDrawerOpen(false)} width={600}>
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
          <Form.Item name="schedule_type" label="定时规则" rules={[{ required: true }]}>
            <Radio.Group>
              <Radio value="once">单次</Radio>
              <Radio value="daily">每天</Radio>
              <Radio value="interval">按间隔</Radio>
            </Radio.Group>
          </Form.Item>
          {scheduleType === 'once' && (
            <Form.Item name="datetime" label="执行时间" rules={[{ required: true }]}>
              <DatePicker showTime format="YYYY-MM-DD HH:mm" style={{ width: '100%' }} />
            </Form.Item>
          )}
          {scheduleType === 'daily' && (
            <>
              <Form.Item name="time" label="执行时间" rules={[{ required: true }]}>
                <TimePicker format="HH:mm" style={{ width: '100%' }} />
              </Form.Item>
              <Form.Item name="weekdays" label="星期" rules={[{ required: true }]}>
                <Checkbox.Group options={[
                  { label: '周一', value: 1 },
                  { label: '周二', value: 2 },
                  { label: '周三', value: 3 },
                  { label: '周四', value: 4 },
                  { label: '周五', value: 5 },
                  { label: '周六', value: 6 },
                  { label: '周日', value: 7 },
                ]} />
              </Form.Item>
            </>
          )}
          {scheduleType === 'interval' && (
            <>
              <Form.Item name="interval_hours" label="间隔（小时）" rules={[{ required: true }]}>
                <Input type="number" min={1} placeholder="输入小时数" />
              </Form.Item>
              <Form.Item name="weekdays" label="星期" rules={[{ required: true }]}>
                <Checkbox.Group options={[
                  { label: '周一', value: 1 },
                  { label: '周二', value: 2 },
                  { label: '周三', value: 3 },
                  { label: '周四', value: 4 },
                  { label: '周五', value: 5 },
                  { label: '周六', value: 6 },
                  { label: '周日', value: 7 },
                ]} />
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
