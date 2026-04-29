import { Drawer, Button, message, Space, Modal, Input, Empty, Card, Typography, Upload, Popconfirm, Breadcrumb, Image, Progress } from 'antd';
import { UploadOutlined, ReloadOutlined, FileOutlined, FolderOutlined, DownloadOutlined, EditOutlined, DeleteOutlined, HomeOutlined, SaveOutlined, EyeOutlined } from '@ant-design/icons';
import { useState, useEffect } from 'react';
import { useDropzone } from 'react-dropzone';
import { workspaceFilesApi } from '@/api/modules/user/workspaceFiles';
import { useIsMobile } from '@/hooks/useIsMobile';

const { Text, Title } = Typography;
const { TextArea } = Input;

interface FileManagerDrawerProps {
  open: boolean;
  onClose: () => void;
  workspaceId: number;
}

export function FileManagerDrawer({ open, onClose, workspaceId }: FileManagerDrawerProps) {
  const [files, setFiles] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [currentPath, setCurrentPath] = useState('');
  const [selectedFile, setSelectedFile] = useState<any>(null);
  const [previewVisible, setPreviewVisible] = useState(false);
  const [previewContent, setPreviewContent] = useState('');
  const [previewType, setPreviewType] = useState<'text' | 'image'>('text');
  const [isEditing, setIsEditing] = useState(false);
  const [editContent, setEditContent] = useState('');
  const [renameVisible, setRenameVisible] = useState(false);
  const [newName, setNewName] = useState('');
  const [mkdirVisible, setMkdirVisible] = useState(false);
  const [newFolderName, setNewFolderName] = useState('');
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadFileName, setUploadFileName] = useState('');
  const isMobile = useIsMobile();

  useEffect(() => {
    if (open) {
      loadFiles();
    }
  }, [open, workspaceId, currentPath]);

  const loadFiles = async () => {
    setLoading(true);
    try {
      const data = await workspaceFilesApi.list(workspaceId);
      // 过滤当前路径下的文件
      const filtered = data.filter((f: any) => {
        const relativePath = f.filename.replace(/^docs\//, '');
        const pathParts = relativePath.split('/');
        const currentParts = currentPath.split('/').filter(Boolean);

        if (currentPath === '') {
          return pathParts.length === 1;
        }
        return pathParts.length === currentParts.length + 1 &&
               relativePath.startsWith(currentPath + '/');
      });
      filtered.sort((a: any, b: any) =>
        new Date(b.created_time).getTime() - new Date(a.created_time).getTime()
      );
      setFiles(filtered);
    } catch (error) {
      message.error('加载文件列表失败');
    } finally {
      setLoading(false);
    }
  };

  const onDrop = async (acceptedFiles: File[]) => {
    for (const file of acceptedFiles) {
      setUploading(true);
      setUploadProgress(0);
      setUploadFileName(file.name);
      try {
        await workspaceFilesApi.upload(workspaceId, file, currentPath, (percent) => {
          setUploadProgress(percent);
        });
        message.success(`${file.name} 上传成功`);
      } catch {
        message.error(`${file.name} 上传失败`);
      } finally {
        setUploading(false);
        setUploadProgress(0);
        setUploadFileName('');
      }
    }
    loadFiles();
  };

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    noClick: true,
  });

  const handleFolderClick = (folder: any) => {
    const folderName = folder.filename.replace(/^docs\//, '').split('/').pop();
    setCurrentPath(currentPath ? `${currentPath}/${folderName}` : folderName);
  };

  const handleBreadcrumbClick = (index: number) => {
    if (index === -1) {
      setCurrentPath('');
    } else {
      const parts = currentPath.split('/').filter(Boolean);
      setCurrentPath(parts.slice(0, index + 1).join('/'));
    }
  };

  const handlePreview = async (file: any) => {
    if (file.type === 'folder') {
      handleFolderClick(file);
      return;
    }

    const fileName = file.filename.replace(/^docs\//, '');
    const ext = fileName.toLowerCase().split('.').pop();
    const imageExts = ['jpg', 'jpeg', 'png', 'gif', 'bmp', 'webp', 'svg'];

    if (imageExts.includes(ext || '')) {
      try {
        const token = localStorage.getItem('dc-auth-storage');
        const accessToken = token ? JSON.parse(token)?.state?.accessToken : '';
        const response = await fetch(`/api/v1/user/workspaces/${workspaceId}/files/${encodeURIComponent(fileName)}`, {
          headers: accessToken ? { 'Authorization': `Bearer ${accessToken}` } : {}
        });
        if (!response.ok) throw new Error('加载图片失败');
        const blob = await response.blob();
        const url = URL.createObjectURL(blob);
        setPreviewType('image');
        setPreviewContent(url);
        setPreviewVisible(true);
      } catch (error: any) {
        message.error('图片预览失败');
      }
    } else {
      try {
        const data = await workspaceFilesApi.read(workspaceId, fileName);
        setPreviewType('text');
        setPreviewContent(data.content);
        setEditContent(data.content);
        setSelectedFile(file);
        setPreviewVisible(true);
      } catch (error: any) {
        message.error(error?.response?.data?.message || '预览失败');
      }
    }
  };

  const handleSave = async () => {
    if (!selectedFile) return;
    try {
      const fileName = selectedFile.filename.replace(/^docs\//, '');
      await workspaceFilesApi.write(workspaceId, fileName, editContent);
      message.success('保存成功');
      setIsEditing(false);
      setPreviewContent(editContent);
    } catch {
      message.error('保存失败');
    }
  };

  const handleDownload = async (file: any) => {
    const fileName = file.filename.replace(/^docs\//, '');
    const url = `/api/v1/user/workspaces/${workspaceId}/files/${encodeURIComponent(fileName)}`;
    try {
      const token = localStorage.getItem('dc-auth-storage');
      const accessToken = token ? JSON.parse(token)?.state?.accessToken : '';
      const response = await fetch(url + '?download=1', {
        headers: accessToken ? { 'Authorization': `Bearer ${accessToken}` } : {}
      });
      if (!response.ok) throw new Error('下载失败');
      const blob = await response.blob();
      const blobUrl = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = blobUrl;
      a.download = fileName.split('/').pop() || fileName;
      a.click();
      URL.revokeObjectURL(blobUrl);
    } catch {
      message.error('下载失败');
    }
  };

  const formatFileSize = (bytes: number) => {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
  };

  const handleRename = (file: any) => {
    setSelectedFile(file);
    setNewName(file.filename.split('/').pop());
    setRenameVisible(true);
  };

  const confirmRename = async () => {
    if (!selectedFile || !newName.trim()) return;
    try {
      const oldPath = selectedFile.filename.replace(/^docs\//, '');
      const parentPath = oldPath.split('/').slice(0, -1).join('/');
      const newPath = parentPath ? `${parentPath}/${newName}` : newName;
      await workspaceFilesApi.rename(workspaceId, oldPath, newPath);
      message.success('重命名成功');
      setRenameVisible(false);
      loadFiles();
    } catch {
      message.error('重命名失败');
    }
  };

  const handleDelete = async (file: any) => {
    try {
      const filePath = file.filename.replace(/^docs\//, '');
      await workspaceFilesApi.delete(workspaceId, filePath);
      message.success('删除成功');
      loadFiles();
    } catch {
      message.error('删除失败');
    }
  };

  const handleCreateFolder = () => {
    setNewFolderName('');
    setMkdirVisible(true);
  };

  const confirmCreateFolder = async () => {
    if (!newFolderName.trim()) return;
    try {
      await workspaceFilesApi.mkdir(workspaceId, newFolderName, currentPath);
      message.success('创建成功');
      setMkdirVisible(false);
      loadFiles();
    } catch {
      message.error('创建失败');
    }
  };

  const pathParts = currentPath.split('/').filter(Boolean);

  return (
    <>
      <Drawer
        title="文件管理"
        placement="right"
        onClose={onClose}
        open={open}
        width={isMobile ? '100%' : 600}
        extra={
          <Space size={8}>
            <Button size="small" icon={<FolderOutlined />} onClick={handleCreateFolder}>
              新建
            </Button>
            <Upload
              showUploadList={false}
              customRequest={async ({ file }) => {
                const f = file as File;
                setUploading(true);
                setUploadProgress(0);
                setUploadFileName(f.name);
                try {
                  await workspaceFilesApi.upload(workspaceId, f, currentPath, (percent) => {
                    setUploadProgress(percent);
                  });
                  message.success('上传成功');
                  loadFiles();
                } catch {
                  message.error('上传失败');
                } finally {
                  setUploading(false);
                  setUploadProgress(0);
                  setUploadFileName('');
                }
              }}
            >
              <Button size="small" icon={<UploadOutlined />}>
                上传
              </Button>
            </Upload>
            <Button size="small" icon={<ReloadOutlined />} onClick={loadFiles} />
          </Space>
        }
      >
        <div {...getRootProps()} style={{ height: '100%' }}>
          <input {...getInputProps()} />
          {uploading && (
            <div style={{ marginBottom: 12 }}>
              <Text type="secondary" style={{ fontSize: 12 }}>{uploadFileName}</Text>
              <Progress percent={uploadProgress} size="small" status="active" />
            </div>
          )}
          {isDragActive && (
            <div style={{
              position: 'absolute',
              top: 0,
              left: 0,
              right: 0,
              bottom: 0,
              background: 'rgba(24, 144, 255, 0.1)',
              border: '2px dashed #1890ff',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              zIndex: 1000,
            }}>
              <div style={{ textAlign: 'center' }}>
                <UploadOutlined style={{ fontSize: 48, color: '#1890ff' }} />
                <div style={{ marginTop: 16, fontSize: 16 }}>拖放文件到这里上传</div>
              </div>
            </div>
          )}

          <Breadcrumb style={{ marginBottom: 16 }}>
            <Breadcrumb.Item>
              <a onClick={() => handleBreadcrumbClick(-1)}>
                <HomeOutlined /> docs
              </a>
            </Breadcrumb.Item>
            {pathParts.map((part, index) => (
              <Breadcrumb.Item key={index}>
                <a onClick={() => handleBreadcrumbClick(index)}>{part}</a>
              </Breadcrumb.Item>
            ))}
          </Breadcrumb>

          <div style={{ padding: '16px 0' }}>
            {files.length === 0 ? (
              <Empty description="暂无文件" />
            ) : (
              <Space direction="vertical" style={{ width: '100%' }} size="middle">
                {files.map((file) => (
                  <Card
                    key={file.path}
                    size="small"
                    hoverable
                    onClick={() => file.type === 'folder' ? handleFolderClick(file) : setSelectedFile(file)}
                    style={{
                      background: selectedFile?.path === file.path ? '#f0f5ff' : undefined,
                    }}
                  >
                    <Space style={{ width: '100%', justifyContent: 'space-between', flexWrap: 'wrap' }}>
                      <Space>
                        {file.type === 'folder' ? (
                          <FolderOutlined style={{ fontSize: 20, color: '#faad14' }} />
                        ) : (
                          <FileOutlined style={{ fontSize: 20, color: '#1890ff' }} />
                        )}
                        <div>
                          <div style={{ fontWeight: 500, wordBreak: 'break-all' }}>{file.filename.split('/').pop()}</div>
                          <Text type="secondary" style={{ fontSize: 12 }}>
                            {file.type === 'folder' ? '文件夹' : `${formatFileSize(file.size)} · ${new Date(file.modified_time).toLocaleString('zh-CN')}`}
                          </Text>
                        </div>
                      </Space>
                      {file.type !== 'folder' && (
                        <Space>
                          <Button size="small" icon={<EyeOutlined />} onClick={(e) => { e.stopPropagation(); handlePreview(file); }} />
                          <Button size="small" icon={<DownloadOutlined />} onClick={(e) => { e.stopPropagation(); handleDownload(file); }} />
                          <Button size="small" icon={<EditOutlined />} onClick={(e) => { e.stopPropagation(); handleRename(file); }} />
                          <Popconfirm title="确定删除?" onConfirm={(e) => { e?.stopPropagation(); handleDelete(file); }}>
                            <Button size="small" danger icon={<DeleteOutlined />} onClick={(e) => e.stopPropagation()} />
                          </Popconfirm>
                        </Space>
                      )}
                    </Space>
                  </Card>
                ))}
              </Space>
            )}
          </div>
        </div>
      </Drawer>

      <Modal
        title="文件预览"
        open={previewVisible}
        onCancel={() => { setPreviewVisible(false); setIsEditing(false); }}
        footer={previewType === 'text' ? (
          <Space>
            {isEditing ? (
              <>
                <Button onClick={() => setIsEditing(false)}>取消</Button>
                <Button type="primary" icon={<SaveOutlined />} onClick={handleSave}>保存</Button>
              </>
            ) : (
              <Button type="primary" icon={<EditOutlined />} onClick={() => setIsEditing(true)}>编辑</Button>
            )}
          </Space>
        ) : null}
        width={isMobile ? '100%' : 800}
      >
        {previewType === 'image' ? (
          <Image src={previewContent} style={{ maxWidth: '100%' }} />
        ) : isEditing ? (
          <TextArea
            value={editContent}
            onChange={(e) => setEditContent(e.target.value)}
            rows={20}
            style={{ fontFamily: 'monospace' }}
          />
        ) : (
          <pre style={{ maxHeight: '60vh', overflow: 'auto', background: '#f5f5f5', padding: 16, borderRadius: 4 }}>
            {previewContent}
          </pre>
        )}
      </Modal>

      <Modal
        title="重命名"
        open={renameVisible}
        onOk={confirmRename}
        onCancel={() => setRenameVisible(false)}
      >
        <Input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="输入新文件名" />
      </Modal>

      <Modal
        title="新建文件夹"
        open={mkdirVisible}
        onOk={confirmCreateFolder}
        onCancel={() => setMkdirVisible(false)}
      >
        <Input value={newFolderName} onChange={(e) => setNewFolderName(e.target.value)} placeholder="输入文件夹名称" />
      </Modal>
    </>
  );
}
