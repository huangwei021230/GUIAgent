import { common } from '@kit.AbilityKit';
import { AgentClient } from '../agent/AgentClient';
import { ActionExecutor } from '../agent/ActionExecutor';
import { SystemInputExecutor } from '../agent/input/SystemInputExecutor';
import { AgentCommand, AgentResult } from '../model/AgentProtocol';

const ROOT_COMPONENT_ID = 'agent-root';

interface ResultViewModel {
  id: string;
  action: string;
  ok: boolean;
  message: string;
  time: string;
  params: string;
  data: string;
}

interface EmptyObject {
}

@Entry
@Component
struct Index {
  @State serverUrl: string = 'ws://127.0.0.1:8766/agent';
  @State status: string = 'disconnected';
  @State logs: string[] = ['GUIAgent local agent ready'];
  @State latestResult: ResultViewModel = {
    id: '-',
    action: 'idle',
    ok: true,
    message: 'Waiting for command',
    time: '--:--:--',
    params: '{}',
    data: '{}'
  };
  @State resultHistory: ResultViewModel[] = [];
  private client?: AgentClient;
  private autoConnectTimer: number = -1;

  aboutToAppear(): void {
    const context = getContext(this) as common.UIAbilityContext;
    const executor = new ActionExecutor((want) => context.startAbility(want), new SystemInputExecutor());
    this.client = new AgentClient(
      executor,
      ROOT_COMPONENT_ID,
      (line: string) => this.appendLog(line),
      (value: string) => {
        this.status = value;
      },
      (command: AgentCommand, result: AgentResult) => this.recordResult(command, result)
    );
    this.autoConnectTimer = setTimeout(() => {
      this.connectServer();
    }, 500);
  }

  aboutToDisappear(): void {
    if (this.autoConnectTimer >= 0) {
      clearTimeout(this.autoConnectTimer);
      this.autoConnectTimer = -1;
    }
    this.client?.close();
  }

  private appendLog(line: string): void {
    const timestamp = new Date().toLocaleTimeString();
    const next = [`${timestamp} ${line}`].concat(this.logs);
    this.logs = next.slice(0, 80);
  }

  private recordResult(command: AgentCommand, result: AgentResult): void {
    const empty: EmptyObject = {};
    const viewModel: ResultViewModel = {
      id: command.id,
      action: result.action,
      ok: result.ok,
      message: result.message,
      time: new Date().toLocaleTimeString(),
      params: this.compactJson(command.params ?? empty),
      data: this.compactJson(result.data ?? empty)
    };
    this.latestResult = viewModel;
    this.resultHistory = [viewModel].concat(this.resultHistory).slice(0, 6);
  }

  private compactJson(value: Object): string {
    const encoded = JSON.stringify(value);
    if (!encoded) {
      return '{}';
    }
    return encoded.length > 96 ? `${encoded.substring(0, 93)}...` : encoded;
  }

  private errorText(err: Error): string {
    return err.message ? err.message : JSON.stringify(err);
  }

  private connectServer(): void {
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
  }

  build() {
    Column({ space: 14 }) {
      Row() {
        Text('GUIAgent-OH')
          .fontSize(24)
          .fontWeight(FontWeight.Bold)
        Blank()
        Row({ space: 6 }) {
          Circle()
            .width(8)
            .height(8)
            .fill(this.status === 'connected' ? '#128A4B' : (this.status === 'connecting' ? '#B7791F' : '#B42318'))
          Text(this.status)
            .fontSize(13)
            .fontColor(this.status === 'connected' ? '#14532D' : '#7F1D1D')
        }
        .height(28)
        .padding({ left: 10, right: 10 })
        .backgroundColor(this.status === 'connected' ? '#DCFCE7' : '#FEF2F2')
        .borderRadius(14)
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
            this.connectServer();
          })
        Button('Send Shot')
          .height(40)
          .layoutWeight(1)
          .onClick(() => {
            this.appendLog('send shot clicked');
            if (!this.client) {
              this.appendLog('send shot skipped: agent client is not ready');
              return;
            }
            this.client.sendScreenshot().catch((err: Error) => {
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

      Column({ space: 10 }) {
        Row() {
          Text('Execution Result')
            .fontSize(16)
            .fontWeight(FontWeight.Medium)
            .fontColor('#111827')
          Blank()
          Text(this.latestResult.time)
            .fontSize(12)
            .fontColor('#6B7280')
        }
        .width('100%')

        Row({ space: 10 }) {
          Text(this.latestResult.ok ? 'OK' : 'ERR')
            .fontSize(12)
            .fontWeight(FontWeight.Bold)
            .fontColor(this.latestResult.ok ? '#166534' : '#991B1B')
            .height(28)
            .padding({ left: 10, right: 10 })
            .backgroundColor(this.latestResult.ok ? '#DCFCE7' : '#FEE2E2')
            .borderRadius(14)
          Text(this.latestResult.action)
            .fontSize(20)
            .fontWeight(FontWeight.Bold)
            .fontColor('#111827')
            .maxLines(1)
            .textOverflow({ overflow: TextOverflow.Ellipsis })
          Blank()
        }
        .width('100%')

        Text(this.latestResult.message)
          .fontSize(13)
          .fontColor('#374151')
          .width('100%')
          .maxLines(2)
          .textOverflow({ overflow: TextOverflow.Ellipsis })

        Row({ space: 8 }) {
          Column({ space: 4 }) {
            Text('Params')
              .fontSize(11)
              .fontColor('#6B7280')
            Text(this.latestResult.params)
              .fontSize(11)
              .fontColor('#1F2937')
              .maxLines(2)
              .textOverflow({ overflow: TextOverflow.Ellipsis })
          }
          .layoutWeight(1)
          .padding(8)
          .backgroundColor('#F9FAFB')
          .borderRadius(6)

          Column({ space: 4 }) {
            Text('Data')
              .fontSize(11)
              .fontColor('#6B7280')
            Text(this.latestResult.data)
              .fontSize(11)
              .fontColor('#1F2937')
              .maxLines(2)
              .textOverflow({ overflow: TextOverflow.Ellipsis })
          }
          .layoutWeight(1)
          .padding(8)
          .backgroundColor('#F9FAFB')
          .borderRadius(6)
        }
        .width('100%')
      }
      .width('100%')
      .padding(14)
      .backgroundColor('#FFFFFF')
      .border({
        width: 1,
        color: this.latestResult.ok ? '#BBF7D0' : '#FECACA'
      })
      .borderRadius(8)

      Column({ space: 6 }) {
        Text('Capabilities')
          .fontSize(15)
          .fontWeight(FontWeight.Medium)
        Text('global_ui_screenshot, agent_ui_screenshot, start_app, click, long_click, swipe, input, clear_text, back, home, keyevent, wait, ping, system_input_control')
          .fontSize(13)
          .fontColor('#333333')
        Text('Screen capture uses SDK 13 system API. Local control is request-driven through system input event injection.')
          .fontSize(12)
          .fontColor('#666666')
      }
      .width('100%')
      .padding(12)
      .backgroundColor('#F6F8FA')
      .borderRadius(8)

      Row() {
        Text('Recent Results')
          .fontSize(15)
          .fontWeight(FontWeight.Medium)
        Blank()
        Text(`${this.resultHistory.length}`)
          .fontSize(12)
          .fontColor('#6B7280')
      }
      .width('100%')

      List({ space: 6 }) {
        ForEach(this.resultHistory, (item: ResultViewModel) => {
          ListItem() {
            Row({ space: 8 }) {
              Text(item.ok ? 'OK' : 'ERR')
                .fontSize(10)
                .fontWeight(FontWeight.Bold)
                .fontColor(item.ok ? '#166534' : '#991B1B')
                .width(34)
              Column({ space: 2 }) {
                Text(`${item.action} · ${item.message}`)
                  .fontSize(12)
                  .fontColor('#111827')
                  .maxLines(1)
                  .textOverflow({ overflow: TextOverflow.Ellipsis })
                Text(item.time)
                  .fontSize(10)
                  .fontColor('#6B7280')
              }
              .layoutWeight(1)
            }
            .width('100%')
            .padding({ left: 10, right: 10, top: 8, bottom: 8 })
            .backgroundColor('#FFFFFF')
            .borderRadius(6)
          }
        }, (item: ResultViewModel) => item.id)
      }
      .height(116)
      .width('100%')
      .padding(6)
      .backgroundColor('#F3F4F6')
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
