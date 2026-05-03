import { useState, useEffect } from 'react';
import { Upload, message, Modal, Image } from 'antd';
import { PlusOutlined, AppstoreOutlined } from '@ant-design/icons';
import type { UploadFile, UploadProps } from 'antd';

const GALLERY_IMAGES = [
  'https://prm.epass.sundray.com/static/sundray-portal/agent%E5%A4%B4%E5%83%8F/20260503/Snipaste_2026-05-03_23-28-07_20260503233154.png',
  'https://prm.epass.sundray.com/static/sundray-portal/agent%E5%A4%B4%E5%83%8F/20260503/Snipaste_2026-05-03_23-28-46_20260503233154.png',
  'https://prm.epass.sundray.com/static/sundray-portal/agent%E5%A4%B4%E5%83%8F/20260503/Snipaste_2026-05-03_23-29-21_20260503233154.png',
  'https://prm.epass.sundray.com/static/sundray-portal/agent%E5%A4%B4%E5%83%8F/20260503/Snipaste_2026-05-03_23-29-33_20260503233154.png',
  'https://prm.epass.sundray.com/static/sundray-portal/agent%E5%A4%B4%E5%83%8F/20260503/Snipaste_2026-05-03_23-29-43_20260503233154.png',
  'https://prm.epass.sundray.com/static/sundray-portal/agent%E5%A4%B4%E5%83%8F/20260503/Snipaste_2026-05-03_23-29-55_20260503233155.png',
  'https://prm.epass.sundray.com/static/sundray-portal/agent%E5%A4%B4%E5%83%8F/20260503/Snipaste_2026-05-03_23-30-10_20260503233155.png',
  'https://prm.epass.sundray.com/static/sundray-portal/agent%E5%A4%B4%E5%83%8F/20260503/Snipaste_2026-05-03_23-30-21_20260503233155.png',
];

export const DEFAULT_AGENT_AVATAR =
  'https://prm.epass.sundray.com/static/sundray-portal/agent%E5%A4%B4%E5%83%8F/20260503/Snipaste_2026-05-03_23-29-55_20260503233155.png';

interface ImageUploadProps {
  value?: string;
  onChange?: (url: string) => void;
}

export default function ImageUpload({ value, onChange }: ImageUploadProps) {
  const [fileList, setFileList] = useState<UploadFile[]>(
    value ? [{ uid: '-1', name: 'image', status: 'done', url: value }] : []
  );
  const [galleryOpen, setGalleryOpen] = useState(false);

  useEffect(() => {
    setFileList(value ? [{ uid: '-1', name: 'image', status: 'done', url: value }] : []);
  }, [value]);

  const handleChange: UploadProps['onChange'] = ({ fileList: newFileList }) => {
    setFileList(newFileList);
  };

  const customRequest = async (options: any) => {
    const { file, onSuccess, onError } = options;
    const formData = new FormData();
    formData.append('file', file);
    try {
      const response = await fetch('/api/v1/upload/image', { method: 'POST', body: formData });
      const result = await response.json();
      if (response.ok) {
        onChange?.(result.url);
        onSuccess(result);
      } else {
        onError(new Error('上传失败'));
      }
    } catch (error) {
      onError(error);
    }
  };

  const beforeUpload = (file: File) => {
    if (!file.type.startsWith('image/')) { message.error('只能上传图片文件'); return false; }
    if (file.size / 1024 / 1024 >= 2) { message.error('图片大小不能超过 2MB'); return false; }
    return true;
  };

  const selectFromGallery = (url: string) => {
    onChange?.(url);
    setGalleryOpen(false);
  };

  return (
    <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}>
      <Upload
        listType="picture-card"
        fileList={fileList}
        onChange={handleChange}
        beforeUpload={beforeUpload}
        customRequest={customRequest}
        maxCount={1}
      >
        {fileList.length === 0 && (
          <div>
            <PlusOutlined />
            <div style={{ marginTop: 8 }}>上传图片</div>
          </div>
        )}
      </Upload>

      <div
        onClick={() => setGalleryOpen(true)}
        style={{
          width: 104,
          height: 104,
          border: '1px dashed #d9d9d9',
          borderRadius: 8,
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'center',
          cursor: 'pointer',
          color: '#666',
          fontSize: 12,
          gap: 4,
        }}
      >
        <AppstoreOutlined style={{ fontSize: 18 }} />
        <span>图库选择</span>
      </div>

      <Modal
        title="选择头像"
        open={galleryOpen}
        onCancel={() => setGalleryOpen(false)}
        footer={null}
        width={480}
      >
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 12, padding: '8px 0' }}>
          {GALLERY_IMAGES.map((url) => (
            <div
              key={url}
              onClick={() => selectFromGallery(url)}
              style={{
                cursor: 'pointer',
                borderRadius: 8,
                overflow: 'hidden',
                border: value === url ? '2px solid #1677ff' : '2px solid transparent',
                transition: 'border-color 0.2s',
              }}
            >
              <Image
                src={url}
                preview={false}
                style={{ width: '100%', aspectRatio: '1', objectFit: 'cover', display: 'block' }}
              />
            </div>
          ))}
        </div>
      </Modal>
    </div>
  );
}
