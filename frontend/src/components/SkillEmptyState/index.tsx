import { Button } from 'antd';
import './index.css';

interface SkillEmptyStateProps {
  onAction?: () => void;
  actionText?: string;
}

export default function SkillEmptyState({ onAction, actionText = '浏览 Skill 市场' }: SkillEmptyStateProps) {
  return (
    <div className="skill-empty-state">
      <div className="empty-state-badge">暂无 Skill</div>
      <h2 className="empty-state-title">还没有安装任何 Skill</h2>
      <p className="empty-state-text">Skill 可以扩展 Agent 的能力，从市场中安装或创建自己的 Skill</p>
      {onAction && (
        <div className="empty-state-actions">
          <Button type="primary" onClick={onAction}>{actionText}</Button>
        </div>
      )}
    </div>
  );
}
