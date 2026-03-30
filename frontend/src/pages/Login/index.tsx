import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Card, Form, Input, Button, Typography, Tabs, message } from 'antd';
import { MailOutlined, LockOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { authApi } from '@/api/modules/auth';
import { ApiError } from '@/api/request';
import { useAuthStore } from '@/stores/authStore';

export default function LoginPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const [loading, setLoading] = useState(false);
  const { setTokens, setUser } = useAuthStore();

  const handleSuccess = async (tokens: { access_token: string; refresh_token: string }) => {
    setTokens(tokens.access_token, tokens.refresh_token);
    const user = await authApi.getMe();
    setUser(user);
    const redirect = searchParams.get('redirect') || '/user/plaza';
    navigate(redirect, { replace: true });
  };

  const onLogin = async (values: { email: string; password: string }) => {
    setLoading(true);
    try {
      const tokens = await authApi.login(values);
      await handleSuccess(tokens);
    } catch {
      message.error(t('login.error'));
    } finally {
      setLoading(false);
    }
  };

  const onRegister = async (values: { email: string; password: string }) => {
    setLoading(true);
    try {
      const tokens = await authApi.register({ email: values.email, password: values.password });
      await handleSuccess(tokens);
    } catch (err) {
      if (err instanceof ApiError && err.code === 40900) {
        message.error(t('login.email_taken'));
      } else {
        message.error(t('login.register_error'));
      }
    } finally {
      setLoading(false);
    }
  };

  const loginForm = (
    <Form layout="vertical" onFinish={onLogin}>
      <Form.Item name="email" rules={[{ required: true, type: 'email', message: t('login.email') }]}>
        <Input prefix={<MailOutlined />} placeholder={t('login.email')} size="large" />
      </Form.Item>
      <Form.Item name="password" rules={[{ required: true, message: t('login.password') }]}>
        <Input.Password prefix={<LockOutlined />} placeholder={t('login.password')} size="large" />
      </Form.Item>
      <Form.Item>
        <Button type="primary" htmlType="submit" loading={loading} block size="large">
          {t('login.submit')}
        </Button>
      </Form.Item>
    </Form>
  );

  const registerForm = (
    <Form layout="vertical" onFinish={onRegister}>
      <Form.Item name="email" rules={[{ required: true, type: 'email', message: t('login.email') }]}>
        <Input prefix={<MailOutlined />} placeholder={t('login.email')} size="large" />
      </Form.Item>
      <Form.Item name="password" rules={[
        { required: true, message: t('login.password') },
        { min: 6, message: t('login.password_min') },
      ]}>
        <Input.Password prefix={<LockOutlined />} placeholder={t('login.password')} size="large" />
      </Form.Item>
      <Form.Item
        name="confirmPassword"
        dependencies={['password']}
        rules={[
          { required: true, message: t('login.confirm_password') },
          ({ getFieldValue }) => ({
            validator(_, value) {
              if (!value || getFieldValue('password') === value) return Promise.resolve();
              return Promise.reject(new Error(t('login.password_mismatch')));
            },
          }),
        ]}
      >
        <Input.Password prefix={<LockOutlined />} placeholder={t('login.confirm_password')} size="large" />
      </Form.Item>
      <Form.Item>
        <Button type="primary" htmlType="submit" loading={loading} block size="large">
          {t('login.register_submit')}
        </Button>
      </Form.Item>
    </Form>
  );

  return (
    <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '100vh' }}>
      <Card style={{ width: 400 }}>
        <Typography.Title level={3} style={{ textAlign: 'center', marginBottom: 24 }}>
          {t('app_name')}
        </Typography.Title>
        <Tabs
          centered
          items={[
            { key: 'login', label: t('login.tab_login'), children: loginForm },
            { key: 'register', label: t('login.tab_register'), children: registerForm },
          ]}
        />
      </Card>
    </div>
  );
}
