export interface Skill {
  id: number;
  org_id: number;
  owner_type: 'global' | 'user';
  owner_id: number | null;
  name: string;
  description: string | null;
  current_version: number;
  status: string;
  creator_id: number | null;
  created_at: string;
}

export interface SkillVersion {
  id: number;
  skill_id: number;
  version: number;
  changelog: string;
  package_path: string;
  publisher_id: number | null;
  published_at: string;
}

export interface SkillBinding {
  id: number;
  workspace_id: number;
  relation_type: 'template_bundled' | 'user_installed' | 'user_created';
  skill_id: number;
  skill_name?: string;
  skill_description?: string;
  installed_version: number;
  latest_version?: number;
  has_update?: boolean;
  status: string;
}

export interface SkillMarketItem {
  skill_id: number;
  name: string;
  description: string | null;
  latest_version: number;
  installed: boolean;
  installed_version?: number;
  has_update?: boolean;
  update_changelogs?: Array<{
    version: number;
    changelog: string;
    published_at: string;
  }>;
}
