export interface ModelProvider {
  id: number;
  org_id: number;
  provider_key: string;
  display_name: string;
  api_endpoint: string | null;
  api_key_encrypted: string | null;
  chat_model: string;
  generate_kwargs?: Record<string, unknown> | null;
  status: string;
  created_at: string;
}

export interface ModelEntry {
  id: number;
  provider_id: number;
  model_key: string;
  display_name: string;
  tags: string | null;
  context_length: number | null;
  is_default: boolean;
  is_restricted: boolean;
  status: string;
}

export interface ActiveModel {
  model_entry_id: number;
}
