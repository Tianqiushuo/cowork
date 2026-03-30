import { useOutletContext } from 'react-router-dom';
import { Button, Tooltip, message } from 'antd';
import { UploadOutlined, DownloadOutlined } from '@ant-design/icons';
import { useRef } from 'react';
import { useTranslation } from 'react-i18next';
import type { WorkspaceContext } from '@/layouts/WorkspaceLayout';
import { useWorkspaceFiles } from './components/WorkspaceFiles/useWorkspaceFiles';
import { FileListPanel } from './components/WorkspaceFiles/FileListPanel';
import { FileEditor } from './components/WorkspaceFiles/FileEditor';
import { workspaceFilesApi } from '@/api/modules/user/workspaceFiles';
import styles from './components/WorkspaceFiles/index.module.less';

export default function WorkspaceFilesPage() {
  const { t } = useTranslation();
  const { workspaceId: wid } = useOutletContext<WorkspaceContext>();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const {
    files,
    selectedFile,
    dailyMemories,
    expandedMemory,
    fileContent,
    loading,
    workspacePath,
    hasChanges,
    enabledFiles,
    setFileContent,
    fetchFiles,
    handleFileClick,
    handleSave,
    handleReset,
    handleToggleFileEnabled,
    handleReorderFiles,
  } = useWorkspaceFiles(wid);

  const handleDownload = async () => {
    try {
      const { blob, filename } = await workspaceFilesApi.download(wid);
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
      document.body.removeChild(a);
      message.success('下载成功');
    } catch (error) {
      console.error('Download failed:', error);
      message.error('下载失败: ' + (error as Error).message);
    }
  };

  const handleFileUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;

    if (!file.name.toLowerCase().endsWith('.zip')) {
      message.error('只支持 ZIP 格式');
      if (fileInputRef.current) fileInputRef.current.value = '';
      return;
    }

    const maxSize = 100 * 1024 * 1024;
    if (file.size > maxSize) {
      message.error(`文件大小超过限制 (${(file.size / (1024 * 1024)).toFixed(2)} MB)`);
      if (fileInputRef.current) fileInputRef.current.value = '';
      return;
    }

    try {
      const result = await workspaceFilesApi.upload(wid, file);
      if (result.success) {
        message.success('上传成功');
        fetchFiles();
      } else {
        message.error('上传失败: ' + result.message);
      }
    } catch (error) {
      console.error('Upload failed:', error);
      message.error('上传失败: ' + (error as Error).message);
    } finally {
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleUploadClick = () => {
    fileInputRef.current?.click();
  };

  return (
    <div className={styles.agentsPage}>
      <div className={styles.header}>
        <h1 className={styles.title}>工作区文件</h1>
        <div className={styles.workspaceInfo}>
          <div className={styles.actionButtons}>
            <Tooltip title="上传 ZIP 文件到工作区 (最大 100MB)" placement="top">
              <Button size="small" onClick={handleUploadClick} icon={<UploadOutlined />}>
                上传
              </Button>
            </Tooltip>
            <Button size="small" onClick={handleDownload} icon={<DownloadOutlined />}>
              下载
            </Button>
          </div>
        </div>
      </div>


      <div className={styles.content}>
        <FileListPanel
          files={files}
          selectedFile={selectedFile}
          dailyMemories={dailyMemories}
          expandedMemory={expandedMemory}
          workspacePath={workspacePath}
          enabledFiles={enabledFiles}
          onRefresh={fetchFiles}
          onFileClick={handleFileClick}
          onDailyMemoryClick={() => {}}
          onToggleEnabled={handleToggleFileEnabled}
          onReorder={handleReorderFiles}
        />

        <FileEditor
          selectedFile={selectedFile}
          fileContent={fileContent}
          loading={loading}
          hasChanges={hasChanges}
          onContentChange={setFileContent}
          onSave={handleSave}
          onReset={handleReset}
        />
      </div>

      <input
        type="file"
        ref={fileInputRef}
        onChange={handleFileUpload}
        style={{ display: 'none' }}
        accept=".zip"
        title="Select a ZIP file (max 100MB)"
      />
    </div>
  );
}

