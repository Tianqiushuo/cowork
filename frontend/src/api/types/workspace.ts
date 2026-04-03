export interface WorkspaceInstanceConfig {
  display_category?: string;
  display_tags?: string[];
  display_icon_url?: string;
  display_order?: number;
  welcome_content?: string;
  example_questions?: { title?: string; content?: string }[];
}

export interface Workspace {
  id: number;
  type: 'template_direct' | 'personal_instance';
  name: string | null;
  description: string | null;
  avatar_url?: string | null;
  instance_config?: WorkspaceInstanceConfig | null;
  source_template_id: number | null;
  template_name: string | null;
  copaw_agent_id: string;
  /** 当前聊天使用的模型条目 ID（PUT /models/active 会更新） */
  default_model_id?: number | null;
  sync_status: string;
  status: string;
  created_at: string;
  /** GET /workspaces/:id 解析：欢迎主文案（对应 welcome_content） */
  chat_welcome_content?: string | null;
  /** 应用描述，用于欢迎区说明文案 */
  chat_app_description?: string | null;
  /** 展示图标 URL（广场模板 display_icon_url 或工作区头像） */
  chat_icon_url?: string | null;
  /** 示例问题，结构与模板/自建表单一致 */
  chat_example_questions?: Array<Record<string, unknown>> | null;
}

export interface UseTemplateResult {
  workspace_id: number;
  copaw_agent_id: string;
  is_new: boolean;
}
