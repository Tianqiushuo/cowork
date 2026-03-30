import { useState, useEffect } from 'react';
import { Card, Row, Col, Statistic, Spin } from 'antd';
import { UserOutlined, AppstoreOutlined, DesktopOutlined, MessageOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { adminDashboardApi, type DashboardOverview } from '@/api/modules/admin/dashboard';

export default function DashboardPage() {
  const { t } = useTranslation();
  const [data, setData] = useState<DashboardOverview | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    adminDashboardApi.overview()
      .then(setData)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <Spin size="large" style={{ display: 'block', margin: '100px auto' }} />;

  return (
    <div>
      <h2 style={{ marginBottom: 24 }}>{t('admin.dashboard')}</h2>
      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <Card><Statistic title="活跃用户" value={data?.total_users ?? 0} prefix={<UserOutlined />} /></Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card><Statistic title="已发布模板" value={data?.total_templates ?? 0} prefix={<AppstoreOutlined />} /></Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card><Statistic title="活跃工作区" value={data?.total_workspaces ?? 0} prefix={<DesktopOutlined />} /></Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card><Statistic title="对话总数" value={data?.total_sessions ?? 0} prefix={<MessageOutlined />} /></Card>
        </Col>
      </Row>
    </div>
  );
}
