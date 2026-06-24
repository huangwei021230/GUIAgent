import { webSocket } from '@kit.NetworkKit';
import {
  AgentCommand,
  AgentAction,
  AgentMessage,
  AgentMessageType,
  AgentResult,
  ErrorPayload,
  EmptyPayload,
  HeartbeatPayload,
  HelloPayload,
  JsonMap,
  ResultPayload,
  WebSocketHeader
} from '../model/AgentProtocol';
import { ActionExecutor } from './ActionExecutor';
import { ScreenProvider } from './ScreenProvider';

export type AgentLogSink = (line: string) => void;
export type AgentStatusSink = (status: string) => void;
export type AgentResultSink = (command: AgentCommand, result: AgentResult) => void;

const RECONNECT_INTERVAL_MS = 5000;
const MAX_RECONNECT_ATTEMPTS = 20;

function nowMessage(type: AgentMessageType, payload?: Object): AgentMessage {
  return {
    type: type,
    timestamp: Date.now(),
    payload: payload
  };
}

function parseCommand(raw: string): AgentCommand | undefined {
  const parsed = JSON.parse(raw) as JsonMap;
  if (parsed['type'] !== 'command') {
    return undefined;
  }
  return {
    type: 'command',
    id: String(parsed['id'] ?? `${Date.now()}`),
    action: String(parsed['action']) as AgentAction,
    params: parsed['params'] as JsonMap | undefined
  };
}

export class AgentClient {
  private socket?: webSocket.WebSocket;
  private connected: boolean = false;
  private connectTimer: number = -1;
  private heartbeatTimer: number = -1;
  private reconnectTimer: number = -1;
  private reconnectUrl: string = '';
  private reconnectAttempts: number = 0;
  private reconnectEnabled: boolean = false;
  private socketVersion: number = 0;
  private readonly screenProvider: ScreenProvider = new ScreenProvider();
  private readonly executor: ActionExecutor;
  private readonly componentId: string;
  private readonly log: AgentLogSink;
  private readonly setStatus: AgentStatusSink;
  private readonly onResult?: AgentResultSink;

  constructor(
    executor: ActionExecutor,
    componentId: string,
    log: AgentLogSink,
    setStatus: AgentStatusSink,
    onResult?: AgentResultSink
  ) {
    this.executor = executor;
    this.componentId = componentId;
    this.log = log;
    this.setStatus = setStatus;
    this.onResult = onResult;
  }

  async connect(url: string): Promise<void> {
    this.reconnectUrl = url;
    this.reconnectAttempts = 0;
    this.reconnectEnabled = true;
    await this.openSocket(url);
  }

  close(): void {
    this.reconnectEnabled = false;
    this.reconnectUrl = '';
    this.reconnectAttempts = 0;
    this.clearReconnectTimer();
    this.closeSocket();
    this.setStatus('disconnected');
  }

  async sendScreenshot(): Promise<void> {
    if (!this.connected) {
      this.log('send shot skipped: websocket is not connected');
      return;
    }
    const screenshot = await this.screenProvider.captureGlobalUi();
    await this.send(nowMessage('screenshot', screenshot));
  }

  async sendStatus(payload: Object): Promise<void> {
    await this.send(nowMessage('status', payload));
  }

  private async openSocket(url: string): Promise<void> {
    this.clearReconnectTimer();
    this.closeSocket();
    this.socket = webSocket.createWebSocket();
    const version = this.socketVersion;
    this.bindEvents(version);
    this.setStatus('connecting');
    this.log(`connect ${url}`);
    this.connectTimer = setTimeout(() => {
      if (this.isCurrentSocket(version) && !this.connected) {
        this.setStatus('error');
        this.log('connect timeout: check the PC server, LAN IP, port, and firewall');
        this.socket?.close().catch(() => undefined);
        this.scheduleReconnect('connect timeout');
      }
    }, 8000);
    const header: WebSocketHeader = { 'x-guiagent-device': 'openharmony-local-agent' };
    try {
      await this.socket.connect(url, { header: header });
    } catch (err) {
      if (!this.isCurrentSocket(version)) {
        return;
      }
      this.clearConnectTimer();
      this.connected = false;
      this.setStatus('error');
      this.log(`connect failed ${this.errorText(err as Error)}`);
      this.socket?.close().catch(() => undefined);
      this.scheduleReconnect('connect failed');
    }
  }

  private closeSocket(): void {
    this.socketVersion += 1;
    this.clearConnectTimer();
    this.stopTimers();
    if (this.socket) {
      this.socket.close().catch(() => undefined);
      this.socket = undefined;
    }
    this.connected = false;
  }

  private bindEvents(version: number): void {
    if (!this.socket) {
      return;
    }

    this.socket.on('open', () => {
      if (!this.isCurrentSocket(version)) {
        return;
      }
      this.clearConnectTimer();
      this.clearReconnectTimer();
      this.connected = true;
      this.reconnectAttempts = 0;
      this.setStatus('connected');
      this.log('websocket open');
      const payload: HelloPayload = {
        agent: 'GUIAgent-OH',
        protocolVersion: 1,
        capabilities: this.executor.getCapabilities()
      };
      this.send(nowMessage('hello', payload)).catch((err: Error) => this.log(`hello send failed ${JSON.stringify(err)}`));
      this.startTimers();
    });

    this.socket.on('message', (_err: Error, value: string | ArrayBuffer) => {
      if (!this.isCurrentSocket(version)) {
        return;
      }
      if (typeof value !== 'string') {
        this.log('ignore binary command');
        return;
      }
      this.handleMessage(value).catch((err: Error) => this.log(`command failed ${JSON.stringify(err)}`));
    });

    this.socket.on('close', () => {
      if (!this.isCurrentSocket(version)) {
        return;
      }
      this.clearConnectTimer();
      this.connected = false;
      this.stopTimers();
      this.setStatus('disconnected');
      this.log('websocket close');
      this.scheduleReconnect('websocket close');
    });

    this.socket.on('error', (err: Error) => {
      if (!this.isCurrentSocket(version)) {
        return;
      }
      this.clearConnectTimer();
      this.connected = false;
      this.stopTimers();
      this.setStatus('error');
      this.log(`websocket error ${JSON.stringify(err)}`);
      this.scheduleReconnect('websocket error');
    });
  }

  private startTimers(): void {
    this.stopTimers();
    this.heartbeatTimer = setInterval(() => {
      const payload: HeartbeatPayload = {
        connected: this.connected,
        timestamp: Date.now()
      };
      this.send(nowMessage('heartbeat', payload)).catch((err: Error) => this.log(`heartbeat failed ${JSON.stringify(err)}`));
    }, 5000);
  }

  private clearConnectTimer(): void {
    if (this.connectTimer >= 0) {
      clearTimeout(this.connectTimer);
      this.connectTimer = -1;
    }
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer >= 0) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = -1;
    }
  }

  private stopTimers(): void {
    if (this.heartbeatTimer >= 0) {
      clearInterval(this.heartbeatTimer);
      this.heartbeatTimer = -1;
    }
  }

  private scheduleReconnect(reason: string): void {
    if (!this.reconnectEnabled || this.connected || this.reconnectUrl.length === 0) {
      return;
    }
    if (this.reconnectTimer >= 0) {
      return;
    }
    if (this.reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
      this.setStatus('error');
      this.log(`reconnect stopped after ${MAX_RECONNECT_ATTEMPTS} attempts`);
      return;
    }

    this.reconnectAttempts += 1;
    const attempt = this.reconnectAttempts;
    this.log(`reconnect ${attempt}/${MAX_RECONNECT_ATTEMPTS} in ${RECONNECT_INTERVAL_MS / 1000}s: ${reason}`);
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = -1;
      if (!this.reconnectEnabled || this.connected || this.reconnectUrl.length === 0) {
        return;
      }
      this.openSocket(this.reconnectUrl).catch((err: Error) => {
        this.log(`reconnect failed ${this.errorText(err)}`);
      });
    }, RECONNECT_INTERVAL_MS);
  }

  private isCurrentSocket(version: number): boolean {
    return version === this.socketVersion;
  }

  private async handleMessage(raw: string): Promise<void> {
    this.log(`recv ${raw}`);
    try {
      const command = parseCommand(raw);
      if (!command) {
        this.log('ignore non-command message');
        return;
      }
      const result = await this.executor.execute(command, this.componentId);
      this.onResult?.(command, result);
      await this.sendResult(command.id, result);
    } catch (err) {
      const payload: ErrorPayload = {
        error: this.errorText(err as Error),
        raw: raw
      };
      await this.send(nowMessage('error', payload));
    }
  }

  private errorText(err: Error): string {
    if (err && err.message) {
      return err.message;
    }
    const encoded = JSON.stringify(err);
    return encoded && encoded !== '{}' ? encoded : String(err);
  }

  private async sendResult(commandId: string, result: AgentResult): Promise<void> {
    const empty: EmptyPayload = {};
    const payload: ResultPayload = {
      ok: result.ok,
      action: result.action,
      message: result.message,
      data: result.data ?? empty
    };
    await this.send({
      type: 'result',
      id: commandId,
      timestamp: Date.now(),
      payload: payload
    });
  }

  private async send(message: AgentMessage): Promise<void> {
    if (!this.socket || !this.connected) {
      this.log(`send ${message.type} skipped: websocket is not connected`);
      return;
    }
    const encoded = JSON.stringify(message);
    await this.socket.send(encoded);
    this.log(`send ${message.type}`);
  }
}
