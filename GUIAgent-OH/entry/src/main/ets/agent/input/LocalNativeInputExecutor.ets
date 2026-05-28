import { NativeInputController } from '../NativeInputController';
import { InputExecutionResult, InputExecutor, Point } from './InputExecutor';

export class LocalNativeInputExecutor implements InputExecutor {
  readonly name: string = 'local_native';
  readonly capabilities: string[] = [
    'native_input_control',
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
    return NativeInputController.click(point.x, point.y);
  }

  async longClick(point: Point, durationMs: number): Promise<InputExecutionResult> {
    return NativeInputController.longClick(point.x, point.y, durationMs);
  }

  async swipe(start: Point, end: Point, durationMs: number): Promise<InputExecutionResult> {
    return NativeInputController.swipe(start.x, start.y, end.x, end.y, durationMs);
  }

  async inputText(text: string, point: Point): Promise<InputExecutionResult> {
    NativeInputController.click(point.x, point.y);
    await this.delay(150);
    return NativeInputController.text(text);
  }

  async keyEvent(_key: string, keyCode: number): Promise<InputExecutionResult> {
    return NativeInputController.keyEvent(keyCode);
  }

  private async delay(milliseconds: number): Promise<void> {
    await new Promise<void>((resolve) => {
      setTimeout(() => resolve(), milliseconds);
    });
  }
}
