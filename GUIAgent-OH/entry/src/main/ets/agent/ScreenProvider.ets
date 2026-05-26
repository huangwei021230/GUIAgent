import { componentSnapshot } from '@kit.ArkUI';
import { image } from '@kit.ImageKit';
import { util } from '@kit.ArkTS';
import screenshot from '@ohos.screenshot';
import { AgentScreenshot } from '../model/AgentProtocol';

function errorText(err: Object): string {
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return JSON.stringify(err);
}

export class ScreenProvider {
  private async packPixelMap(pixelMap: image.PixelMap, scope: 'agent_ui' | 'global_ui'): Promise<AgentScreenshot> {
    const imageInfo = await pixelMap.getImageInfo();
    const packer = image.createImagePacker();
    const packed = await packer.packToData(pixelMap, {
      format: 'image/jpeg',
      quality: 70
    });
    const base64 = new util.Base64Helper().encodeToStringSync(new Uint8Array(packed));
    await pixelMap.release();

    return {
      status: 'ok',
      scope: scope,
      mime: 'image/jpeg',
      width: imageInfo.size.width,
      height: imageInfo.size.height,
      base64: base64
    };
  }

  async captureAgentUi(componentId: string): Promise<AgentScreenshot> {
    try {
      const pixelMap = await componentSnapshot.get(componentId);
      return await this.packPixelMap(pixelMap, 'agent_ui');
    } catch (err) {
      return {
        status: 'error',
        scope: 'agent_ui',
        reason: errorText(err as Object)
      };
    }
  }

  async captureGlobalUi(): Promise<AgentScreenshot> {
    try {
      const pixelMap = await screenshot.save();
      return await this.packPixelMap(pixelMap, 'global_ui');
    } catch (err) {
      return {
        status: 'error',
        scope: 'global_ui',
        reason: errorText(err as Object)
      };
    }
  }
}
