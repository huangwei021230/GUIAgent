export type AgentMessageType =
  'hello' | 'heartbeat' | 'screenshot' | 'command' | 'result' | 'error' | 'status';

export type AgentAction =
  'screenshot' | 'click' | 'long_click' | 'longClick' | 'long_press' | 'swipe' | 'input' | 'clear_text' |
  'back' | 'home' | 'keyevent' | 'start_app' | 'wait' | 'ping';

export type JsonValue = string | number | boolean | null | Object;
export type JsonMap = Record<string, JsonValue>;

export interface AgentMessage {
  type: AgentMessageType;
  id?: string;
  deviceId?: string;
  timestamp: number;
  payload?: Object;
}

export interface AgentCommand {
  type: 'command';
  id: string;
  action: AgentAction;
  params?: JsonMap;
}

export interface AgentResult {
  ok: boolean;
  action: string;
  message: string;
  data?: Object;
}

export interface AgentScreenshot {
  status: 'ok' | 'unsupported' | 'error';
  scope: 'agent_ui' | 'global_ui';
  mime?: string;
  width?: number;
  height?: number;
  base64?: string;
  reason?: string;
}

export interface HelloPayload {
  agent: string;
  protocolVersion: number;
  capabilities: string;
}

export interface HeartbeatPayload {
  connected: boolean;
  timestamp: number;
}

export interface TimestampPayload {
  timestamp: number;
}

export interface UnsupportedPayload {
  capability: string;
  requestedAction: string;
}

export interface StartAppPayload {
  bundleName: string;
  abilityName: string;
}

export interface ErrorPayload {
  error: string;
  raw: string;
}

export interface ResultPayload {
  ok: boolean;
  action: string;
  message: string;
  data: Object;
}

export interface WebSocketHeader {
  'x-guiagent-device': string;
}

export interface EmptyPayload {
}
