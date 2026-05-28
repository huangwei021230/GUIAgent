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
    this.close();
    this.socket = webSocket.createWebSocket();
    this.bindEvents();
    this.setStatus('connecting');
    this.log(`connect ${url}`);
    this.connectTimer = setTimeout(() => {
      if (!this.connected) {
        this.setStatus('error');
        this.log('connect timeout: check the PC server, LAN IP, port, and firewall');
        this.socket?.close().catch(() => undefined);
      }
    }, 8000);
    const header: WebSocketHeader = { 'x-guiagent-device': 'openharmony-local-agent' };
    await this.socket.connect(url, { header: header });
  }

  close(): void {
    this.clearConnectTimer();
    this.stopTimers();
    if (this.socket) {
      this.socket.close().catch(() => undefined);
      this.socket = undefined;
    }
    this.connected = false;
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

  private bindEvents(): void {
    if (!this.socket) {
      return;
    }

    this.socket.on('open', () => {
      this.clearConnectTimer();
      this.connected = true;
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
      if (typeof value !== 'string') {
        this.log('ignore binary command');
        return;
      }
      this.handleMessage(value).catch((err: Error) => this.log(`command failed ${JSON.stringify(err)}`));
    });

    this.socket.on('close', () => {
      this.clearConnectTimer();
      this.connected = false;
      this.stopTimers();
      this.setStatus('disconnected');
      this.log('websocket close');
    });

    this.socket.on('error', (err: Error) => {
      this.clearConnectTimer();
      this.connected = false;
      this.setStatus('error');
      this.log(`websocket error ${JSON.stringify(err)}`);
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

  private stopTimers(): void {
    if (this.heartbeatTimer >= 0) {
      clearInterval(this.heartbeatTimer);
      this.heartbeatTimer = -1;
    }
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
