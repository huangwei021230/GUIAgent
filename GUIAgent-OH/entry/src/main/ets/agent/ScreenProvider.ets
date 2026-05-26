import { componentSnapshot } from '@kit.ArkUI';
import { image } from '@kit.ImageKit';
import { util } from '@kit.ArkTS';
import { AgentScreenshot } from '../model/AgentProtocol';

export class ScreenProvider {
  async captureAgentUi(componentId: string): Promise<AgentScreenshot> {
    try {
      const pixelMap = await componentSnapshot.get(componentId);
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
        scope: 'agent_ui',
        mime: 'image/jpeg',
        width: imageInfo.size.width,
        height: imageInfo.size.height,
        base64: base64
      };
    } catch (err) {
      return {
        status: 'error',
        scope: 'agent_ui',
        reason: JSON.stringify(err)
      };
    }
  }

  async captureGlobalUi(): Promise<AgentScreenshot> {
    return {
      status: 'unsupported',
      scope: 'global_ui',
      reason: 'Global UI screenshots require screen-capture authorization or a privileged/system implementation.'
    };
  }
}
