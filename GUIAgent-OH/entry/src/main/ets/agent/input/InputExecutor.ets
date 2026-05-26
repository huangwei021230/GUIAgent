export interface Point {
  x: number;
  y: number;
}

export interface InputExecutionResult {
  backend: string;
  code: number;
  details?: Object;
}

export interface InputExecutor {
  readonly name: string;
  readonly capabilities: string[];

  isReady(): boolean;

  click(point: Point): Promise<InputExecutionResult>;

  longClick(point: Point, durationMs: number): Promise<InputExecutionResult>;

  swipe(start: Point, end: Point, durationMs: number): Promise<InputExecutionResult>;

  inputText(text: string, point: Point): Promise<InputExecutionResult>;

  keyEvent(key: string, keyCode: number): Promise<InputExecutionResult>;
}

export function success(backend: string, code: number = 0, details?: Object): InputExecutionResult {
  const result: InputExecutionResult = {
    backend: backend,
    code: code
  };
  if (details) {
    result.details = details;
  }
  return result;
}
