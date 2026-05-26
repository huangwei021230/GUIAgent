import { common, Want } from '@kit.AbilityKit';
import {
  AgentCommand,
  AgentResult,
  JsonMap,
  StartAppPayload,
  TimestampPayload,
  UnsupportedPayload
} from '../model/AgentProtocol';
import { ScreenProvider } from './ScreenProvider';

function valueAsString(params: JsonMap | undefined, key: string): string {
  const value = params?.[key];
  return typeof value === 'string' ? value : '';
}

function valueAsNumber(params: JsonMap | undefined, key: string, fallback: number): number {
  const value = params?.[key];
  return typeof value === 'number' ? value : fallback;
}

export class ActionExecutor {
  private readonly screenProvider: ScreenProvider = new ScreenProvider();
  private readonly context: common.UIAbilityContext;

  constructor(context: common.UIAbilityContext) {
    this.context = context;
  }

  async execute(command: AgentCommand, componentId: string): Promise<AgentResult> {
    try {
      switch (command.action) {
        case 'screenshot':
          return this.captureScreenshot(componentId, command.params);
        case 'start_app':
          return this.startApp(command.params);
        case 'wait':
          return this.wait(command.params);
        case 'ping':
          const payload: TimestampPayload = { timestamp: Date.now() };
          return {
            ok: true,
            action: command.action,
            message: 'pong',
            data: payload
          };
        case 'click':
        case 'swipe':
        case 'input':
        case 'back':
        case 'home':
          const unsupported: UnsupportedPayload = {
            capability: 'restricted_global_control',
            requestedAction: command.action
          };
          return {
            ok: false,
            action: command.action,
            message: 'unsupported: global input injection requires AccessibilityExtension or system privileges',
            data: unsupported
          };
        default:
          return {
            ok: false,
            action: command.action,
            message: `unsupported action: ${command.action}`
          };
      }
    } catch (err) {
      return {
        ok: false,
        action: command.action,
        message: JSON.stringify(err)
      };
    }
  }

  private async captureScreenshot(componentId: string, params: JsonMap | undefined): Promise<AgentResult> {
    const scope = valueAsString(params, 'scope');
    const screenshot = scope === 'global_ui'
      ? await this.screenProvider.captureGlobalUi()
      : await this.screenProvider.captureAgentUi(componentId);

    return {
      ok: screenshot.status === 'ok',
      action: 'screenshot',
      message: screenshot.status,
      data: screenshot
    };
  }

  private async startApp(params: JsonMap | undefined): Promise<AgentResult> {
    const bundleName = valueAsString(params, 'bundleName');
    const abilityName = valueAsString(params, 'abilityName');
    if (!bundleName) {
      return {
        ok: false,
        action: 'start_app',
        message: 'bundleName is required'
      };
    }

    const want: Want = {
      bundleName: bundleName
    };
    if (abilityName) {
      want.abilityName = abilityName;
    }
    await this.context.startAbility(want);
    const payload: StartAppPayload = {
      bundleName: bundleName,
      abilityName: abilityName
    };
    return {
      ok: true,
      action: 'start_app',
      message: 'started',
      data: payload
    };
  }

  private async wait(params: JsonMap | undefined): Promise<AgentResult> {
    const milliseconds = valueAsNumber(params, 'milliseconds', 1000);
    await new Promise<void>((resolve) => {
      setTimeout(() => resolve(), milliseconds);
    });
    return {
      ok: true,
      action: 'wait',
      message: `waited ${milliseconds}ms`
    };
  }
}
