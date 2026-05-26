import type AccessibilityExtensionAbility from '@ohos.application.AccessibilityExtensionAbility';
import { GesturePath } from '@ohos.accessibility.GesturePath';
import { GesturePoint } from '@ohos.accessibility.GesturePoint';
import type { AccessibilityElement, AccessibilityExtensionContext } from '@ohos.application.AccessibilityExtensionAbility';

function errorText(err: Object): string {
  if (err instanceof Error && err.message) {
    return err.message;
  }
  const encoded = JSON.stringify(err);
  return encoded && encoded !== '{}' ? encoded : String(err);
}

function gesture(points: Array<GesturePoint>, durationMs: number): GesturePath {
  const path = new GesturePath(durationMs);
  path.points = points;
  path.durationTime = durationMs;
  return path;
}

export class AccessibilityControlRegistry {
  private static context?: AccessibilityExtensionContext;

  static attach(ability: AccessibilityExtensionAbility): void {
    AccessibilityControlRegistry.context = ability.context;
  }

  static detach(): void {
    AccessibilityControlRegistry.context = undefined;
  }

  static isReady(): boolean {
    return AccessibilityControlRegistry.context !== undefined;
  }

  static async click(x: number, y: number): Promise<void> {
    const context = AccessibilityControlRegistry.requireContext();
    await context.injectGesture(gesture([
      new GesturePoint(x, y),
      new GesturePoint(x, y)
    ], 80));
  }

  static async longClick(x: number, y: number, durationMs: number): Promise<void> {
    const context = AccessibilityControlRegistry.requireContext();
    await context.injectGesture(gesture([
      new GesturePoint(x, y),
      new GesturePoint(x, y)
    ], Math.max(500, durationMs)));
  }

  static async swipe(startX: number, startY: number, endX: number, endY: number, durationMs: number): Promise<void> {
    const context = AccessibilityControlRegistry.requireContext();
    await context.injectGesture(gesture([
      new GesturePoint(startX, startY),
      new GesturePoint(endX, endY)
    ], Math.max(100, durationMs)));
  }

  static async inputText(text: string): Promise<void> {
    const context = AccessibilityControlRegistry.requireContext();
    const focused = await context.getFocusElement(false);
    await focused.performAction('setText', { text: text });
  }

  static async performSystemAction(action: 'back' | 'home'): Promise<void> {
    const context = AccessibilityControlRegistry.requireContext();
    const candidates: Array<AccessibilityElement | undefined> = [];
    try {
      candidates.push(await context.getFocusElement(false));
    } catch (_) {
      candidates.push(undefined);
    }
    try {
      candidates.push(await context.getWindowRootElement());
    } catch (_) {
      candidates.push(undefined);
    }

    const errors: string[] = [];
    for (const element of candidates) {
      if (!element) {
        continue;
      }
      try {
        await element.performAction(action);
        return;
      } catch (err) {
        errors.push(errorText(err as Object));
      }
    }
    throw new Error(`${action} is not available through accessibility elements: ${errors.join('; ')}`);
  }

  private static requireContext(): AccessibilityExtensionContext {
    if (!AccessibilityControlRegistry.context) {
      throw new Error('Accessibility extension is not connected. Enable GUIAgent Accessibility in system accessibility settings.');
    }
    return AccessibilityControlRegistry.context;
  }
}
