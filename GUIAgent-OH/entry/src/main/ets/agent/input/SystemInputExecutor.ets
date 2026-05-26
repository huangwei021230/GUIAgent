import inputEventClient from '@ohos.multimodalInput.inputEventClient';
import { Action as TouchAction, SourceType, ToolType, Touch, TouchEvent } from '@ohos.multimodalInput.touchEvent';
import { InputExecutionResult, InputExecutor, Point } from './InputExecutor';

export class SystemInputExecutor implements InputExecutor {
  readonly name: string = 'system_input';
  readonly capabilities: string[] = [
    'system_input_control',
    'click',
    'long_click',
    'swipe',
    'input',
    'keyevent'
  ];
  private eventId: number = 1;

  isReady(): boolean {
    return true;
  }

  async click(point: Point): Promise<InputExecutionResult> {
    await this.injectTap(point, 80);
    return this.success();
  }

  async longClick(point: Point, durationMs: number): Promise<InputExecutionResult> {
    await this.injectTap(point, Math.max(500, durationMs));
    return this.success();
  }

  async swipe(start: Point, end: Point, durationMs: number): Promise<InputExecutionResult> {
    await this.injectSwipe(start, end, durationMs);
    return this.success();
  }

  async inputText(text: string, point: Point): Promise<InputExecutionResult> {
    await this.injectTap(point, 80);
    await this.delay(150);
    for (let index = 0; index < text.length; index += 1) {
      const keyCode = this.keyCodeForAscii(text.charAt(index));
      if (keyCode <= 0) {
        throw new Error(`system input does not support character: ${text.charAt(index)}`);
      }
      await this.injectKey(keyCode);
      await this.delay(20);
    }
    return this.success();
  }

  async keyEvent(_key: string, keyCode: number): Promise<InputExecutionResult> {
    await this.injectKey(keyCode);
    return this.success();
  }

  private success(): InputExecutionResult {
    return {
      backend: 'system_input_event_client',
      code: 0
    };
  }

  private async injectTap(point: Point, holdMs: number): Promise<void> {
    const downTime = Date.now();
    inputEventClient.injectTouchEvent({
      touchEvent: this.touchEvent(TouchAction.DOWN, point, downTime)
    });
    await this.delay(Math.max(40, holdMs));
    inputEventClient.injectTouchEvent({
      touchEvent: this.touchEvent(TouchAction.UP, point, downTime)
    });
  }

  private async injectSwipe(start: Point, end: Point, durationMs: number): Promise<void> {
    const downTime = Date.now();
    const safeDuration = Math.max(80, durationMs);
    const steps = Math.max(3, Math.min(20, Math.round(safeDuration / 40)));
    inputEventClient.injectTouchEvent({
      touchEvent: this.touchEvent(TouchAction.DOWN, start, downTime)
    });
    for (let step = 1; step < steps; step += 1) {
      await this.delay(Math.round(safeDuration / steps));
      const ratio = step / steps;
      const point: Point = {
        x: Math.round(start.x + (end.x - start.x) * ratio),
        y: Math.round(start.y + (end.y - start.y) * ratio)
      };
      inputEventClient.injectTouchEvent({
        touchEvent: this.touchEvent(TouchAction.MOVE, point, downTime)
      });
    }
    await this.delay(Math.round(safeDuration / steps));
    inputEventClient.injectTouchEvent({
      touchEvent: this.touchEvent(TouchAction.UP, end, downTime)
    });
  }

  private touchEvent(action: TouchAction, point: Point, downTime: number): TouchEvent {
    const eventTime = Date.now();
    const touch: Touch = {
      id: 0,
      pressedTime: downTime,
      screenX: point.x,
      screenY: point.y,
      windowX: point.x,
      windowY: point.y,
      pressure: action === TouchAction.UP ? 0 : 1,
      width: 8,
      height: 8,
      tiltX: 0,
      tiltY: 0,
      toolX: point.x,
      toolY: point.y,
      toolWidth: 8,
      toolHeight: 8,
      rawX: point.x,
      rawY: point.y,
      toolType: ToolType.FINGER
    };
    return {
      id: this.nextEventId(),
      deviceId: 0,
      actionTime: eventTime,
      screenId: 0,
      windowId: -1,
      action: action,
      touch: touch,
      touches: [touch],
      sourceType: SourceType.TOUCH_SCREEN
    };
  }

  private async injectKey(keyCode: number): Promise<void> {
    inputEventClient.injectKeyEvent({
      keyEvent: {
        isPressed: true,
        keyCode: keyCode,
        keyDownDuration: 0,
        isIntercepted: false
      }
    });
    await this.delay(30);
    inputEventClient.injectKeyEvent({
      keyEvent: {
        isPressed: false,
        keyCode: keyCode,
        keyDownDuration: 30,
        isIntercepted: false
      }
    });
  }

  private nextEventId(): number {
    this.eventId += 1;
    return this.eventId;
  }

  private keyCodeForAscii(character: string): number {
    const code = character.charCodeAt(0);
    if (code >= 48 && code <= 57) {
      return 2000 + code - 48;
    }
    if (code >= 65 && code <= 90) {
      return 2017 + code - 65;
    }
    if (code >= 97 && code <= 122) {
      return 2017 + code - 97;
    }
    if (character === ',') {
      return 2043;
    }
    if (character === '.') {
      return 2044;
    }
    if (character === ' ') {
      return 2050;
    }
    if (character === '-') {
      return 2057;
    }
    if (character === '=') {
      return 2058;
    }
    if (character === '/') {
      return 2064;
    }
    if (character === '@') {
      return 2065;
    }
    if (character === '+') {
      return 2066;
    }
    return 0;
  }

  private async delay(milliseconds: number): Promise<void> {
    await new Promise<void>((resolve) => {
      setTimeout(() => resolve(), milliseconds);
    });
  }
}
