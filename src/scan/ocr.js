// Takes a photo of a label and reads its text on the phone. The photo and the
// text never leave the device: ML Kit runs offline, nothing is uploaded, and
// the photo file is deleted as soon as the text is read.
import { Capacitor } from '@capacitor/core';

export const canScanLabels = () => Capacitor.isNativePlatform();

export async function scanLabelText() {
  if (!canScanLabels()) throw Object.assign(new Error('Scanning works in the Pill-AI phone app.'), { code: 'web' });
  const { Camera, EncodingType } = await import('@capacitor/camera');
  const { TextRecognition } = await import('@capacitor-mlkit/text-recognition');

  let photo;
  try {
    photo = await Camera.takePhoto({
      quality: 90,
      correctOrientation: true,
      encodingType: EncodingType.JPEG,
      saveToGallery: false,
    });
  } catch (e) {
    // Closing the camera without a photo isn't an error worth showing.
    throw Object.assign(new Error('No photo taken.'), { code: 'cancelled', cause: e });
  }
  if (!photo?.uri) throw Object.assign(new Error('No photo taken.'), { code: 'cancelled' });

  try {
    // takePhoto can return a bare file path; ML Kit opens the image through
    // Uri.parse, which needs a scheme.
    const path = /^[a-z]+:\/\//i.test(photo.uri) ? photo.uri : `file://${photo.uri}`;
    const { text } = await TextRecognition.processImage({ path });
    return text || '';
  } finally {
    await deletePhoto(photo.uri);
  }
}

async function deletePhoto(uri) {
  try {
    const { Filesystem } = await import('@capacitor/filesystem');
    await Filesystem.deleteFile({ path: uri });
  } catch {
    // The file sits in the app's private cache, which Android clears anyway.
  }
}
