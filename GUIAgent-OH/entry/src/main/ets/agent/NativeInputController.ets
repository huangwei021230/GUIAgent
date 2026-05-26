import nativeInput from 'libentry.so';

export interface NativeInputStatus {
  backend: string;
  code: number;
}

function ensureSuccess(action: string, code: number): NativeInputStatus {
  if (code !== 0) {
    throw new Error(`${action} native input failed with code ${code}`);
  }
  return {
    backend: 'oh_input_manager',
    code: code
  };
}

export class NativeInputController {
  static click(x: number, y: number): NativeInputStatus {
    return ensureSuccess('click', nativeInput.click(x, y));
  }

  static longClick(x: number, y: number, durationMs: number): NativeInputStatus {
    return ensureSuccess('long_click', nativeInput.longClick(x, y, durationMs));
  }

  static swipe(startX: number, startY: number, endX: number, endY: number, durationMs: number): NativeInputStatus {
    return ensureSuccess('swipe', nativeInput.swipe(startX, startY, endX, endY, durationMs));
  }

  static keyEvent(keyCode: number): NativeInputStatus {
    return ensureSuccess('keyevent', nativeInput.keyEvent(keyCode));
  }

  static text(value: string): NativeInputStatus {
    return ensureSuccess('text', nativeInput.text(value));
  }
}
