import AccessibilityExtensionAbility, { AccessibilityEvent } from '@ohos.application.AccessibilityExtensionAbility';
import { KeyEvent } from '@ohos.multimodalInput.keyEvent';
import { AccessibilityControlRegistry } from '../agent/AccessibilityControlRegistry';
import { ActionExecutor } from '../agent/ActionExecutor';
import { AgentClient } from '../agent/AgentClient';
import { AccessibilityInputExecutor } from '../agent/input/AccessibilityInputExecutor';

const ACCESSIBILITY_COMPONENT_ID = 'guiagent-accessibility';
const DEFAULT_SERVER_URL = 'ws://192.168.60.126:8766/agent';

export default class GuiAgentAccessibilityAbility extends AccessibilityExtensionAbility {
  private client?: AgentClient;

  onConnect(): void {
    AccessibilityControlRegistry.attach(this);
    const executor = new ActionExecutor((want) => this.context.startAbility(want), new AccessibilityInputExecutor());
    this.client = new AgentClient(
      executor,
      ACCESSIBILITY_COMPONENT_ID,
      (_line: string) => undefined,
      (_value: string) => undefined
    );
    this.client.connect(DEFAULT_SERVER_URL).catch((_err: Error) => undefined);
  }

  onDisconnect(): void {
    this.client?.close();
    this.client = undefined;
    AccessibilityControlRegistry.detach();
  }

  onAccessibilityEvent(_event: AccessibilityEvent): void {
  }

  onKeyEvent(_keyEvent: KeyEvent): boolean {
    return false;
  }
}
