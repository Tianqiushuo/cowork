import { useState, useEffect } from 'react';
import { Upload, message } from 'antd';
import { PlusOutlined } from '@ant-design/icons';
import type { UploadFile, UploadProps } from 'antd';

interface ImageUploadProps {
  value?: string;
  onChange?: (url: string) => void;
}

export default function ImageUpload({ value, onChange }: ImageUploadProps) {
  const [fileList, setFileList] = useState<UploadFile[]>(
    value ? [{ uid: '-1', name: 'image', status: 'done', url: value }] : []
  );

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
      const response = await fetch('/api/v1/upload/image', {
        method: 'POST',
        body: formData,
      });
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
    const isImage = file.type.startsWith('image/');
    if (!isImage) {
      message.error('只能上传图片文件');
      return false;
    }
    const isLt2M = file.size / 1024 / 1024 < 2;
    if (!isLt2M) {
      message.error('图片大小不能超过 2MB');
      return false;
    }
    return true;
  };

  return (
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
  );
}
