import { common } from '@kit.AbilityKit';
import { AgentClient } from '../agent/AgentClient';
import { ActionExecutor } from '../agent/ActionExecutor';

const ROOT_COMPONENT_ID = 'agent-root';

@Entry
@Component
struct Index {
  @State serverUrl: string = 'ws://192.168.x.x:8766/agent';
  @State status: string = 'disconnected';
  @State logs: string[] = ['GUIAgent local agent ready'];
  private client?: AgentClient;

  aboutToAppear(): void {
    const context = getContext(this) as common.UIAbilityContext;
    const executor = new ActionExecutor(context);
    this.client = new AgentClient(
      executor,
      ROOT_COMPONENT_ID,
      (line: string) => this.appendLog(line),
      (value: string) => {
        this.status = value;
      }
    );
  }

  aboutToDisappear(): void {
    this.client?.close();
  }

  private appendLog(line: string): void {
    const timestamp = new Date().toLocaleTimeString();
    const next = [`${timestamp} ${line}`].concat(this.logs);
    this.logs = next.slice(0, 80);
  }

  private errorText(err: Error): string {
    return err.message ? err.message : JSON.stringify(err);
  }

  build() {
    Column({ space: 12 }) {
      Row() {
        Text('GUIAgent-OH')
          .fontSize(24)
          .fontWeight(FontWeight.Bold)
        Blank()
        Text(this.status)
          .fontSize(13)
          .fontColor(this.status === 'connected' ? '#0A7F38' : '#8A2D2D')
      }
      .width('100%')

      TextInput({ text: this.serverUrl, placeholder: 'ws://host:port/agent' })
        .height(44)
        .fontSize(15)
        .onChange((value: string) => {
          this.serverUrl = value;
        })

      Row({ space: 8 }) {
        Button('Connect')
          .height(40)
          .layoutWeight(1)
          .onClick(() => {
            const url = this.serverUrl.trim();
            if (url.length === 0) {
              this.status = 'error';
              this.appendLog('connect failed: server url is empty');
              return;
            }
            if (url.includes('127.0.0.1') || url.includes('localhost')) {
              this.appendLog('127.0.0.1 points to this device. Use the PC LAN IP when the server runs on PC.');
            }
            this.client?.connect(url).catch((err: Error) => {
              this.status = 'error';
              this.appendLog(`connect failed ${this.errorText(err)}`);
            });
          })
        Button('Send Shot')
          .height(40)
          .layoutWeight(1)
          .onClick(() => {
            this.client?.sendScreenshot().catch((err: Error) => {
              this.appendLog(`screenshot failed ${JSON.stringify(err)}`);
            });
          })
        Button('Close')
          .height(40)
          .layoutWeight(1)
          .onClick(() => {
            this.client?.close();
          })
      }
      .width('100%')

      Column({ space: 6 }) {
        Text('Capabilities')
          .fontSize(15)
          .fontWeight(FontWeight.Medium)
        Text('agent_ui_screenshot, start_app, wait, ping')
          .fontSize(13)
          .fontColor('#333333')
        Text('Global screenshot and input injection return unsupported unless a privileged Accessibility/system executor is added.')
          .fontSize(12)
          .fontColor('#666666')
      }
      .width('100%')
      .padding(12)
      .backgroundColor('#F6F8FA')
      .borderRadius(8)

      Text('Runtime Log')
        .fontSize(15)
        .fontWeight(FontWeight.Medium)
        .width('100%')

      List({ space: 4 }) {
        ForEach(this.logs, (line: string) => {
          ListItem() {
            Text(line)
              .fontSize(12)
              .fontColor('#202124')
              .width('100%')
          }
        }, (line: string) => line)
      }
      .layoutWeight(1)
      .width('100%')
      .padding(8)
      .backgroundColor('#FFFFFF')
      .border({
        width: 1,
        color: '#E5E7EB'
      })
      .borderRadius(8)
    }
    .id(ROOT_COMPONENT_ID)
    .width('100%')
    .height('100%')
    .padding(16)
    .backgroundColor('#FAFAFA')
  }
}
