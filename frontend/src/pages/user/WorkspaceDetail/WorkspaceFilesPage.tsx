import { useOutletContext } from 'react-router-dom';
import type { WorkspaceContext } from '@/layouts/WorkspaceLayout';
import { useWorkspaceFiles } from './components/WorkspaceFiles/useWorkspaceFiles';
import { FileListPanel } from './components/WorkspaceFiles/FileListPanel';
import { FileEditor } from './components/WorkspaceFiles/FileEditor';
import styles from './components/WorkspaceFiles/index.module.less';

export default function WorkspaceFilesPage() {
  const { workspaceId: wid } = useOutletContext<WorkspaceContext>();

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

  return (
    <div className={styles.agentsPage}>
      <div className={styles.header}>
        <h1 className={styles.title}>工作区文件</h1>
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
    </div>
  );
}

