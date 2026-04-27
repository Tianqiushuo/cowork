import { Result } from 'antd';

export default function QwBindResult() {
  return (
    <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', height: '100vh' }}>
      <Result
        status="success"
        title="企业微信认证成功"
        subTitle="请返回正常对话使用"
      />
    </div>
  );
}
