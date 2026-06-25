import { Want } from '@kit.AbilityKit';
import {
  AgentCommand,
  AgentResult,
  JsonMap,
  StartAppPayload
} from '../model/AgentProtocol';
import { InputExecutor, Point } from './input/InputExecutor';
import { LocalNativeInputExecutor } from './input/LocalNativeInputExecutor';
import { ScreenProvider } from './ScreenProvider';

interface SwipePayload {
  startX: number;
  startY: number;
  endX: number;
  endY: number;
  speed: number;
}

interface InputClickPayload {
  x: number;
  y: number;
  backend: string;
  code: number;
}

interface InputLongClickPayload {
  x: number;
  y: number;
  durationMs: number;
  backend: string;
  code: number;
}

interface InputSwipePayload {
  startX: number;
  startY: number;
  endX: number;
  endY: number;
  speed: number;
  durationMs: number;
  backend: string;
  code: number;
}

interface InputPayload {
  x: number;
  y: number;
  textLength: number;
}

interface InputTextPayload {
  x: number;
  y: number;
  textLength: number;
  backend: string;
  code: number;
}

interface ClearTextPayload {
  x: number;
  y: number;
  maxChars: number;
  backend: string;
  code: number;
}

interface KeyEventPayload {
  key: string;
  keyCode: number;
}

interface InputKeyEventPayload {
  key: string;
  keyCode: number;
  backend: string;
  code: number;
}

interface PingPayload {
  timestamp: number;
  nativeInputReady: boolean;
  inputBackend: string;
}

function valueAsString(params: JsonMap | undefined, key: string): string {
  const value = params?.[key];
  return typeof value === 'string' ? value : '';
}

function valueAsNumber(params: JsonMap | undefined, key: string, fallback: number): number {
  const value = params?.[key];
  return typeof value === 'number' ? value : fallback;
}

function valueAsPoint(params: JsonMap | undefined, fallback: Point): Point {
  return {
    x: Math.round(valueAsNumber(params, 'x', fallback.x)),
    y: Math.round(valueAsNumber(params, 'y', fallback.y))
  };
}

function errorText(err: Object): string {
  if (err instanceof Error && err.message) {
    return err.message;
  }
  const encoded = JSON.stringify(err);
  return encoded && encoded !== '{}' ? encoded : String(err);
}

export class ActionExecutor {
  private readonly screenProvider: ScreenProvider = new ScreenProvider();
  private readonly startAbilityHandler: StartAbilityHandler;
  private readonly inputExecutor: InputExecutor;
  private lastPoint: Point = { x: 360, y: 320 };
  private screenWidth: number = 720;
  private screenHeight: number = 1280;

  constructor(startAbilityHandler: StartAbilityHandler, inputExecutor?: InputExecutor) {
    this.startAbilityHandler = startAbilityHandler;
    this.inputExecutor = inputExecutor ?? new LocalNativeInputExecutor();
  }

  getInputBackendName(): string {
    return this.inputExecutor.name;
  }

  getCapabilities(): string {
    const base = [
      'global_ui_screenshot',
      'agent_ui_screenshot',
      'start_app',
      'back',
      'home',
      'wait',
      'ping',
      'clear_text'
    ];
    return base.concat(this.inputExecutor.capabilities).join(',');
  }

  async execute(command: AgentCommand, componentId: string): Promise<AgentResult> {
    try {
      switch (command.action) {
        case 'screenshot':
          return this.captureScreenshot(componentId, command.params);
        case 'start_app':
          return this.startApp(command.params);
        case 'click':
          return this.click(command.params);
        case 'long_click':
        case 'longClick':
        case 'long_press':
          return this.longClick(command.params);
        case 'swipe':
          return this.swipe(command.params);
        case 'input':
          return this.input(command.params);
        case 'clear_text':
          return this.clearText(command.params);
        case 'back':
          return this.back();
        case 'home':
          return this.home();
        case 'keyevent':
          return this.keyevent(command.params);
        case 'wait':
          return this.wait(command.params);
        case 'ping':
          const payload: PingPayload = {
            timestamp: Date.now(),
            nativeInputReady: this.inputExecutor.isReady(),
            inputBackend: this.inputExecutor.name
          };
          return {
            ok: true,
            action: command.action,
            message: 'pong',
            data: payload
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
        message: errorText(err as Object)
      };
    }
  }

  private async captureScreenshot(componentId: string, params: JsonMap | undefined): Promise<AgentResult> {
    const scope = valueAsString(params, 'scope');
    const screenshot = scope === 'global_ui'
      ? await this.screenProvider.captureGlobalUi()
      : await this.screenProvider.captureAgentUi(componentId);
    if (typeof screenshot.width === 'number' && typeof screenshot.height === 'number') {
      this.screenWidth = screenshot.width;
      this.screenHeight = screenshot.height;
    }

    return {
      ok: screenshot.status === 'ok',
      action: 'screenshot',
      message: screenshot.status,
      data: screenshot
    };
  }

  private async click(params: JsonMap | undefined): Promise<AgentResult> {
    const point = valueAsPoint(params, this.lastPoint);
    const status = await this.inputExecutor.click(point);
    this.lastPoint = point;
    const payload: InputClickPayload = {
      x: point.x,
      y: point.y,
      backend: status.backend,
      code: status.code
    };
    const result: AgentResult = {
      ok: true,
      action: 'click',
      message: 'clicked',
      data: payload
    };
    return result;
  }

  private async longClick(params: JsonMap | undefined): Promise<AgentResult> {
    const point = valueAsPoint(params, this.lastPoint);
    const durationMs = Math.max(500, Math.min(Math.round(valueAsNumber(params, 'durationMs', 700)), 2000));
    const status = await this.inputExecutor.longClick(point, durationMs);
    this.lastPoint = point;
    const payload: InputLongClickPayload = {
      x: point.x,
      y: point.y,
      durationMs: durationMs,
      backend: status.backend,
      code: status.code
    };
    const result: AgentResult = {
      ok: true,
      action: 'long_click',
      message: 'long clicked',
      data: payload
    };
    return result;
  }

  private async swipe(params: JsonMap | undefined): Promise<AgentResult> {
    const start: Point = {
      x: Math.round(valueAsNumber(params, 'startX', valueAsNumber(params, 'start_x', 360))),
      y: Math.round(valueAsNumber(params, 'startY', valueAsNumber(params, 'start_y', 960)))
    };
    const end: Point = {
      x: Math.round(valueAsNumber(params, 'endX', valueAsNumber(params, 'end_x', 360))),
      y: Math.round(valueAsNumber(params, 'endY', valueAsNumber(params, 'end_y', 320)))
    };
    const speed = Math.round(valueAsNumber(params, 'speed', 600));
    const durationMs = this.speedToDuration(start, end, speed);
    const status = await this.inputExecutor.swipe(start, end, durationMs);
    this.lastPoint = end;
    const payload: SwipePayload = {
      startX: start.x,
      startY: start.y,
      endX: end.x,
      endY: end.y,
      speed: speed
    };
    const nativePayload: InputSwipePayload = {
      startX: payload.startX,
      startY: payload.startY,
      endX: payload.endX,
      endY: payload.endY,
      speed: payload.speed,
      durationMs: durationMs,
      backend: status.backend,
      code: status.code
    };
    const result: AgentResult = {
      ok: true,
      action: 'swipe',
      message: 'swiped',
      data: nativePayload
    };
    return result;
  }

  private async input(params: JsonMap | undefined): Promise<AgentResult> {
    const text = valueAsString(params, 'text');
    if (!text) {
      return {
        ok: false,
        action: 'input',
        message: 'text is required'
      };
    }
    if (!this.isAsciiWithoutSpaces(text)) {
      return {
        ok: false,
        action: 'input',
        message: 'input supports English/ASCII text without spaces in the current task setup'
      };
    }
    const point = valueAsPoint(params, this.lastPoint);
    const status = await this.inputExecutor.inputText(text, point);
    this.lastPoint = point;
    const payload: InputPayload = {
      x: point.x,
      y: point.y,
      textLength: text.length
    };
    const nativePayload: InputTextPayload = {
      x: payload.x,
      y: payload.y,
      textLength: payload.textLength,
      backend: status.backend,
      code: status.code
    };
    const result: AgentResult = {
      ok: true,
      action: 'input',
      message: 'input text',
      data: nativePayload
    };
    return result;
  }

  private async clearText(params: JsonMap | undefined): Promise<AgentResult> {
    const point = valueAsPoint(params, this.lastPoint);
    const maxChars = Math.max(1, Math.min(Math.round(valueAsNumber(params, 'maxChars', 80)), 200));
    await this.inputExecutor.click(point);
    await this.delay(120);
    let status = await this.inputExecutor.keyEvent('DEL', 2055);
    for (let index = 0; index < maxChars; index += 1) {
      status = await this.inputExecutor.keyEvent('DEL', 2055);
      status = await this.inputExecutor.keyEvent('FORWARD_DEL', 2071);
    }
    this.lastPoint = point;
    const payload: ClearTextPayload = {
      x: point.x,
      y: point.y,
      maxChars: maxChars,
      backend: status.backend,
      code: status.code
    };
    return {
      ok: true,
      action: 'clear_text',
      message: 'cleared text',
      data: payload
    };
  }

  private async back(): Promise<AgentResult> {
    const status = await this.inputExecutor.keyEvent('BACK', 2);
    return {
      ok: true,
      action: 'back',
      message: 'pressed back',
      data: status
    };
  }

  private async home(): Promise<AgentResult> {
    const status = await this.inputExecutor.keyEvent('HOME', 1);
    return {
      ok: true,
      action: 'home',
      message: 'pressed home',
      data: status
    };
  }

  private async keyevent(params: JsonMap | undefined): Promise<AgentResult> {
    const key = valueAsString(params, 'key').toUpperCase();
    if (key === 'BACK') {
      return this.back();
    }
    if (key === 'HOME') {
      return this.home();
    }

    const keyCode = Math.round(valueAsNumber(params, 'keyCode', this.defaultKeyCode(key)));
    if (keyCode <= 0) {
      return {
        ok: false,
        action: 'keyevent',
        message: `unsupported keyevent: ${key}`
      };
    }
    const status = await this.inputExecutor.keyEvent(key, keyCode);
    const payload: KeyEventPayload = {
      key: key,
      keyCode: keyCode
    };
    const nativePayload: InputKeyEventPayload = {
      key: payload.key,
      keyCode: payload.keyCode,
      backend: status.backend,
      code: status.code
    };
    const result: AgentResult = {
      ok: true,
      action: 'keyevent',
      message: 'triggered key',
      data: nativePayload
    };
    return result;
  }

  private defaultKeyCode(key: string): number {
    if (key === 'ENTER' || key === 'KEYCODE_ENTER') {
      return 2054;
    }
    if (key === 'DEL' || key === 'DELETE' || key === 'BACKSPACE' || key === 'KEYCODE_DEL') {
      return 2055;
    }
    if (key === 'FORWARD_DEL' || key === 'KEYCODE_FORWARD_DEL') {
      return 2071;
    }
    if (key === 'BACK' || key === 'KEYCODE_BACK') {
      return 2;
    }
    if (key === 'HOME' || key === 'KEYCODE_HOME') {
      return 1;
    }
    return 0;
  }

  private speedToDuration(start: Point, end: Point, speed: number): number {
    const dx = end.x - start.x;
    const dy = end.y - start.y;
    const distance = Math.sqrt(dx * dx + dy * dy);
    const safeSpeed = Math.max(200, Math.min(speed, 40000));
    return Math.max(80, Math.min(1500, Math.round(distance * 1000 / safeSpeed)));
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
    await this.startAbilityHandler(want);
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
    await this.delay(milliseconds);
    return {
      ok: true,
      action: 'wait',
      message: `waited ${milliseconds}ms`
    };
  }

  private isAsciiWithoutSpaces(text: string): boolean {
    for (let index = 0; index < text.length; index += 1) {
      const code = text.charCodeAt(index);
      if (code > 127 || code <= 32) {
        return false;
      }
    }
    return true;
  }

  private async delay(milliseconds: number): Promise<void> {
    await new Promise<void>((resolve) => {
      setTimeout(() => resolve(), milliseconds);
    });
  }
}

export type StartAbilityHandler = (want: Want) => Promise<void>;
