import { AccessibilityControlRegistry } from '../AccessibilityControlRegistry';
import { InputExecutionResult, InputExecutor, Point, success } from './InputExecutor';

export class AccessibilityInputExecutor implements InputExecutor {
  readonly name: string = 'accessibility';
  readonly capabilities: string[] = [
    'accessibility_input_control',
    'click',
    'long_click',
    'swipe',
    'input',
    'keyevent'
  ];

  isReady(): boolean {
    return AccessibilityControlRegistry.isReady();
  }

  async click(point: Point): Promise<InputExecutionResult> {
    await AccessibilityControlRegistry.click(point.x, point.y);
    return success(this.name);
  }

  async longClick(point: Point, durationMs: number): Promise<InputExecutionResult> {
    await AccessibilityControlRegistry.longClick(point.x, point.y, durationMs);
    return success(this.name);
  }

  async swipe(start: Point, end: Point, durationMs: number): Promise<InputExecutionResult> {
    await AccessibilityControlRegistry.swipe(start.x, start.y, end.x, end.y, durationMs);
    return success(this.name);
  }

  async inputText(text: string, point: Point): Promise<InputExecutionResult> {
    await AccessibilityControlRegistry.click(point.x, point.y);
    await this.delay(150);
    await AccessibilityControlRegistry.inputText(text);
    return success(this.name);
  }

  async keyEvent(key: string, _keyCode: number): Promise<InputExecutionResult> {
    if (key === 'BACK' || key === 'KEYCODE_BACK') {
      await AccessibilityControlRegistry.performSystemAction('back');
      return success(this.name);
    }
    if (key === 'HOME' || key === 'KEYCODE_HOME') {
      await AccessibilityControlRegistry.performSystemAction('home');
      return success(this.name);
    }
    throw new Error(`Accessibility executor does not support keyevent ${key}`);
  }

  private async delay(milliseconds: number): Promise<void> {
    await new Promise<void>((resolve) => {
      setTimeout(() => resolve(), milliseconds);
    });
  }
}
