import { Card } from 'antd';
import './index.css';

interface SkillCardProps {
  name: string;
  description?: string | null;
  status?: 'active' | 'disabled' | 'detached';
  version?: number;
  latestVersion?: number;
  hasUpdate?: boolean;
  ownerTag?: { label: string; color: string; bg: string };
  onClick?: () => void;
  actions?: React.ReactNode;
}

export default function SkillCard({
  name,
  description,
  status = 'active',
  version,
  latestVersion,
  hasUpdate,
  ownerTag,
  onClick,
  actions,
}: SkillCardProps) {
  const isActive = status === 'active';
  const isDetached = status === 'detached';

  return (
    <Card
      hoverable
      onClick={onClick}
      className={`skill-card ${isActive ? 'enabled-card' : ''}`}
      style={{ cursor: onClick ? 'pointer' : 'default' }}
    >
      <div className="card-body">
        <div className="card-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <h3 className="skill-title">{name}</h3>
            {ownerTag && (
              <span
                className="owner-tag"
                style={{ color: ownerTag.color, background: ownerTag.bg }}
              >
                {ownerTag.label}
              </span>
            )}
          </div>
          <div className="status-container">
            <span className={`status-dot ${isActive ? 'enabled' : 'disabled'}`} />
            <span className={`status-text ${isActive ? 'enabled' : 'disabled'}`}>
              {isActive ? '可用' : isDetached ? '已移除' : '已禁用'}
            </span>
          </div>
        </div>

        <div className="description-section">
          <div className="info-label">描述</div>
          <div className="info-block description-content">
            {description || '暂无描述'}
          </div>
        </div>

        <div className="meta-stack">
          {version !== undefined && (
            <div className="info-section">
              <div className="info-label">版本</div>
              <div className="info-block">v{version}</div>
            </div>
          )}
          {hasUpdate && latestVersion && (
            <div className="info-section">
              <div className="info-label">可升级</div>
              <div className="info-block" style={{ color: '#1890ff' }}>
                v{latestVersion} 可用
              </div>
            </div>
          )}
        </div>
      </div>

      {actions && <div className="card-footer">{actions}</div>}
    </Card>
  );
}
