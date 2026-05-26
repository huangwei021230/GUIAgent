export const click: (x: number, y: number) => number;
export const longClick: (x: number, y: number, durationMs: number) => number;
export const swipe: (startX: number, startY: number, endX: number, endY: number, durationMs: number) => number;
export const keyEvent: (keyCode: number) => number;
export const text: (value: string) => number;
