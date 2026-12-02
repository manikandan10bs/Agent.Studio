export interface User {
  id: number;
  email: string;
  full_name: string;
  role: 'admin' | 'creator';
  is_active: boolean;
}

export interface Model {
  id: number;
  provider_id: number;
  provider_name: string;
  model_identifier: string;
  display_name: string;
  is_enabled: boolean;
  context_window: number;
  supports_streaming: boolean;
  supports_rag: boolean;
  supports_vision: boolean;
  supports_live: boolean;
}

export interface ProviderCredential {
  key_hint: string;
  is_valid: boolean;
  last_tested_at?: string;
  last_error?: string;
}

export interface Provider {
  id: number;
  name: string;
  display_name: string;
  is_configured: boolean;
  credentials?: ProviderCredential;
  models: Model[];
}

export interface Document {
  id: number;
  knowledge_base_id: number;
  filename: string;
  file_type: string;
  file_size: number;
  status: 'uploading' | 'processing' | 'completed' | 'failed';
  error_message?: string;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeBase {
  id: number;
  creator_id: number;
  name: string;
  description: string;
  documents: Document[];
  created_at: string;
}

export interface Agent {
  id: number;
  creator_id: number;
  name: string;
  slug: string;
  description: string;
  avatar_url?: string;
  personality?: string;
  base_model_id?: number;
  base_model_name?: string;
  provider_name?: string;
  model_supports_vision?: boolean;
  model_supports_live?: boolean;
  system_instructions: string;
  conversation_starters: string[];
  temperature?: number;
  max_tokens?: number;
  capability_rag: boolean;
  capability_memory: boolean;
  capability_streaming: boolean;
  enabled_tools?: string[];
  tools_config?: Record<string, any>;
  status: 'draft' | 'tested' | 'published' | 'unpublished';
  current_version: number;
  is_public: boolean;
  created_at: string;
  updated_at: string;
}

export interface PublicAgent {
  id: number;
  name: string;
  slug: string;
  description: string;
  avatar_url?: string;
  model_name?: string;
  model_supports_vision?: boolean;
  model_supports_live?: boolean;
  conversation_starters: string[];
  capability_rag: boolean;
  capability_streaming: boolean;
  enabled_tools?: string[];
  created_at: string;
}

export interface ToolExecutionInfo {
  tool_id: string;
  tool_name: string;
  parameters?: Record<string, any>;
  args?: Record<string, any>;
  success: boolean;
  execution_time_ms: number;
  output_preview?: string;
  download_url?: string;
  error?: string;
}

export interface SystemTool {
  id: string;
  name: string;
  description: string;
  category: string;
  icon: string;
  is_enabled: boolean;
  config_schema?: Record<string, any>;
  created_at?: string;
  updated_at?: string;
}

export interface ToolExecutionResult {
  success: boolean;
  tool_id: string;
  data?: any;
  error?: string;
  execution_time_ms: number;
  download_url?: string;
  output_preview?: string;
}

export interface Citation {
  source: string;
  page: number;
  score: number;
  snippet: string;
}

export interface Message {
  id?: number;
  conversation_id?: number;
  role: 'user' | 'assistant' | 'system';
  content: string;
  image_url?: string;         // Attached image data URI or URL
  imagePreview?: string;      // Client-side preview (before sending)
  citations?: Citation[];
  tools?: ToolExecutionInfo[];
  latency_ms?: number;
  token_usage?: number;
  created_at?: string;
}

export interface Conversation {
  id: number;
  agent_id: number;
  title: string;
  is_demo: boolean;
  messages: Message[];
  created_at: string;
  updated_at: string;
}

export interface DashboardStats {
  total_users: number;
  active_users: number;
  total_agents: number;
  published_agents: number;
  total_conversations: number;
  total_tokens_used: number;
  estimated_cost: number;
  total_errors: number;
}

export interface UsageStats {
  provider_name: string;
  model_identifier: string;
  total_requests: number;
  total_tokens: number;
  avg_latency_ms: number;
  error_count: number;
}

export interface AuditLog {
  id: number;
  user_id?: number;
  user_email?: string;
  action: string;
  entity_type: string;
  entity_id?: string;
  details_json?: string;
  ip_address?: string;
  created_at: string;
}

// Live session types
export type LiveMessageType =
  | 'setup_complete'
  | 'audio'
  | 'transcript'
  | 'error'
  | 'session_ended';

export interface LiveMessage {
  type: LiveMessageType;
  text?: string;
  role?: 'user' | 'model';
  data?: string;         // base64 audio PCM16
  mime_type?: string;
  message?: string;
  agent_name?: string;
  supports_audio?: boolean;
}
