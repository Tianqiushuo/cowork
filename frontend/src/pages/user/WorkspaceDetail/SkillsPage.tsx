import { useState, useEffect, useCallback, useRef } from 'react';
import { useOutletContext } from 'react-router-dom';
import { Button, message, Spin, Drawer } from 'antd';
import { ShopOutlined, UploadOutlined } from '@ant-design/icons';
import { workspaceSkillsApi } from '@/api/modules/user/workspaceSkills';
import { invalidateWarmup } from '@/utils/warmupManager';
import SkillCard from '@/components/SkillCard';
import SkillDetailDrawer from '@/components/SkillDetailDrawer';
import SkillEmptyState from '@/components/SkillEmptyState';
import type { SkillBinding, SkillMarketItem } from '@/api/types';
import type { WorkspaceContext } from '@/layouts/WorkspaceLayout';
import './SkillsPage.css';

export default function SkillsPage() {
  const { workspaceId: wid } = useOutletContext<WorkspaceContext>();
  const [skills, setSkills] = useState<SkillBinding[]>([]);
  const [market, setMarket] = useState<SkillMarketItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [marketOpen, setMarketOpen] = useState(false);
  const [marketLoading, setMarketLoading] = useState(false);
  const [detailOpen, setDetailOpen] = useState(false);
  const [selectedSkill, setSelectedSkill] = useState<SkillBinding | null>(null);
  const [changelog, setChangelog] = useState<Array<{ version: number; changelog: string; published_at: string }>>([]);
  const [uploading, setUploading] = useState(false);
  const [uninstallingId, setUninstallingId] = useState<number | null>(null);
  const [installingId, setInstallingId] = useState<number | null>(null);
  const uploadInputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setSkills(await workspaceSkillsApi.installed(wid));
    } catch {
      message.error('加载失败');
    }
    setLoading(false);
  }, [wid]);

  useEffect(() => {
    load();
  }, [load]);

  const openMarket = async () => {
    setMarketOpen(true);
    setMarketLoading(true);
    try {
      setMarket(await workspaceSkillsApi.market(wid));
    } catch {
      message.error('加载市场失败');
    }
    setMarketLoading(false);
  };

  const handleInstall = async (skillId: number) => {
    if (installingId !== null) return;
    setInstallingId(skillId);
    try {
      await workspaceSkillsApi.install(wid, skillId);
      message.success('安装成功');
      invalidateWarmup(wid);
      load();
      setMarket((prev) => prev.map((m) => (m.skill_id === skillId ? { ...m, installed: true } : m)));
    } catch {
      message.error('安装失败');
    } finally {
      setInstallingId(null);
    }
  };

  const handleUpgrade = async (bindingId: number) => {
    try {
      await workspaceSkillsApi.upgrade(wid, bindingId);
      message.success('升级成功');
      invalidateWarmup(wid);
      load();
    } catch {
      message.error('升级失败');
    }
  };

  const handleUninstall = async (bindingId: number) => {
    setUninstallingId(bindingId);
    try {
      await workspaceSkillsApi.uninstall(wid, bindingId);
      message.success('已卸载');
      invalidateWarmup(wid);
      await load();
    } catch {
      message.error('卸载失败');
    } finally {
      setUninstallingId(null);
    }
  };

  const openDetail = async (skill: SkillBinding) => {
    setSelectedSkill(skill);
    if (skill.has_update) {
      try {
        const logs = await workspaceSkillsApi.changelog(wid, skill.id);
        setChangelog(logs);
      } catch {
        setChangelog([]);
      }
    } else {
      setChangelog([]);
    }
    setDetailOpen(true);
  };

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    try {
      const result = await workspaceSkillsApi.uploadZip(wid, file);
      message.success(`上传成功: ${result.skill.name}`);
      await load();
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '上传失败');
      console.error('Upload error:', err);
    } finally {
      setUploading(false);
      if (uploadInputRef.current) uploadInputRef.current.value = '';
    }
  };

  if (loading) return <Spin style={{ display: 'block', margin: '40px auto' }} />;

  return (
    <div className="skills-page">
      <div className="page-header">
        <h1 className="page-title">Skills</h1>
        <div style={{ display: 'flex', gap: 8 }}>
          <Button
            icon={<UploadOutlined />}
            loading={uploading}
            disabled={uploading}
            onClick={() => uploadInputRef.current?.click()}
          >
            上传 Skill
          </Button>
          <Button icon={<ShopOutlined />} type="primary" onClick={openMarket}>
            Skill 市场
          </Button>
        </div>
      </div>

      <input
        ref={uploadInputRef}
        type="file"
        accept=".zip"
        style={{ display: 'none' }}
        disabled={uploading}
        onChange={handleUpload}
      />

      <Spin spinning={uploading} tip="上传中…" size="large">
        <div className="skills-page-spin-inner">
          {skills.length === 0 ? (
            <SkillEmptyState onAction={openMarket} actionText="浏览 Skill 市场" />
          ) : (
            <div className="skills-grid">
              {skills.map((s) => (
                <SkillCard
                  key={s.id}
                  name={s.skill_name || `Skill #${s.skill_id}`}
                  description={s.skill_description}
                  status={s.status as 'active' | 'detached'}
                  version={s.installed_version}
                  latestVersion={s.latest_version}
                  hasUpdate={s.has_update}
                  ownerTag={
                    s.relation_type === 'template_bundled'
                      ? { label: '模板内置', color: '#52c41a', bg: 'rgba(82,196,26,0.1)' }
                      : s.relation_type === 'user_created'
                      ? { label: '我的', color: '#fa8c16', bg: 'rgba(250,140,22,0.1)' }
                      : { label: '已安装', color: '#1890ff', bg: 'rgba(24,144,255,0.1)' }
                  }
                  onClick={() => openDetail(s)}
                  actions={
                    <>
                      {s.has_update && (
                        <Button
                          type="link"
                          size="small"
                          disabled={uninstallingId !== null}
                          onClick={(e) => {
                            e.stopPropagation();
                            handleUpgrade(s.id);
                          }}
                        >
                          升级
                        </Button>
                      )}
                      <Button
                        type="link"
                        size="small"
                        danger
                        loading={uninstallingId === s.id}
                        disabled={uninstallingId !== null && uninstallingId !== s.id}
                        onClick={(e) => {
                          e.stopPropagation();
                          handleUninstall(s.id);
                        }}
                      >
                        卸载
                      </Button>
                    </>
                  }
                />
              ))}
            </div>
          )}
        </div>
      </Spin>

      <Drawer title="Skill 市场" open={marketOpen} onClose={() => setMarketOpen(false)} width={720}>
        {marketLoading ? (
          <Spin style={{ display: 'block', margin: '40px auto' }} />
        ) : (
          <div className="skills-grid">
            {market.map((item) => (
              <SkillCard
                key={item.skill_id}
                name={item.name}
                description={item.description}
                version={item.latest_version}
                ownerTag={{ label: '全局', color: '#615ced', bg: 'rgba(97,92,237,0.1)' }}
                actions={
                  item.installed ? (
                    <Button size="small" disabled>
                      已安装
                    </Button>
                  ) : (
                    <Button
                      size="small"
                      type="primary"
                      loading={installingId === item.skill_id}
                      disabled={installingId !== null}
                      onClick={() => handleInstall(item.skill_id)}
                    >
                      安装
                    </Button>
                  )
                }
              />
            ))}
          </div>
        )}
      </Drawer>

      <SkillDetailDrawer
        open={detailOpen}
        onClose={() => {
          setDetailOpen(false);
          setSelectedSkill(null);
          setChangelog([]);
        }}
        title={selectedSkill?.skill_name || ''}
        description={selectedSkill?.skill_description}
        version={selectedSkill?.installed_version}
        changelog={changelog}
      />
    </div>
  );
}
