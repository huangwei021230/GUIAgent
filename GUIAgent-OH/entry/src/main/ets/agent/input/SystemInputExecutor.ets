import { NativeInputController } from '../NativeInputController';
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

  isReady(): boolean {
    return true;
  }

  async click(point: Point): Promise<InputExecutionResult> {
    return this.withBackend(NativeInputController.click(point.x, point.y));
  }

  async longClick(point: Point, durationMs: number): Promise<InputExecutionResult> {
    return this.withBackend(NativeInputController.longClick(point.x, point.y, durationMs));
  }

  async swipe(start: Point, end: Point, durationMs: number): Promise<InputExecutionResult> {
    return this.withBackend(NativeInputController.swipe(start.x, start.y, end.x, end.y, durationMs));
  }

  async inputText(text: string, point: Point): Promise<InputExecutionResult> {
    NativeInputController.click(point.x, point.y);
    await this.delay(150);
    return this.withBackend(NativeInputController.text(text));
  }

  async keyEvent(_key: string, keyCode: number): Promise<InputExecutionResult> {
    return this.withBackend(NativeInputController.keyEvent(keyCode));
  }

  private withBackend(result: InputExecutionResult): InputExecutionResult {
    return {
      backend: `system_${result.backend}`,
      code: result.code
    };
  }

  private async delay(milliseconds: number): Promise<void> {
    await new Promise<void>((resolve) => {
      setTimeout(() => resolve(), milliseconds);
    });
  }
}
