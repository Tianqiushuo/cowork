import { useState, useEffect } from "react";
import { message } from "antd";
import { useTranslation } from "react-i18next";
import { workspaceFilesApi } from "../../../../../api/modules/user/workspaceFiles";
import { workspaceMemoryApi } from "../../../../../api/modules/user/workspaceMemory";

export interface MarkdownFile {
  filename: string;
  path: string;
  size: number;
  created_time: string;
  modified_time: string;
  updated_at?: string;
  enabled?: boolean;
}

export interface DailyMemoryFile {
  date: string;
  path: string;
  size: number;
  created_time: string;
  modified_time: string;
  updated_at: string;
}

const getParentDir = (filePath: string): string => {
  const match = filePath.match(/^(.*)[/\\]/);
  return match ? match[1] : filePath;
};

export const useWorkspaceFiles = (workspaceId: number) => {
  const { t } = useTranslation();
  const [files, setFiles] = useState<MarkdownFile[]>([]);
  const [selectedFile, setSelectedFile] = useState<MarkdownFile | null>(null);
  const [dailyMemories, setDailyMemories] = useState<DailyMemoryFile[]>([]);
  const [expandedMemory, setExpandedMemory] = useState(false);
  const [fileContent, setFileContent] = useState("");
  const [originalContent, setOriginalContent] = useState("");
  const [loading, setLoading] = useState(false);
  const [workspacePath, setWorkspacePath] = useState<string | null>(null);
  const [enabledFiles, setEnabledFiles] = useState<string[]>([]);

  const sortFilesByEnabled = (fileList: MarkdownFile[], currentEnabledFiles: string[]) => {
    const safeEnabled = Array.isArray(currentEnabledFiles) ? currentEnabledFiles : [];
    return [...fileList].sort((a, b) => {
      const aIndex = safeEnabled.indexOf(a.filename);
      const bIndex = safeEnabled.indexOf(b.filename);
      const aEnabled = aIndex !== -1;
      const bEnabled = bIndex !== -1;
      if (aEnabled && bEnabled) return aIndex - bIndex;
      if (aEnabled) return -1;
      if (bEnabled) return 1;
      return a.filename.localeCompare(b.filename);
    });
  };

  const fetchEnabledFiles = async () => {
    try {
      const result = await workspaceFilesApi.getSystemPromptFiles(workspaceId);
      const enabled = Array.isArray(result) ? result : [];
      setEnabledFiles(enabled);
      return enabled;
    } catch (error) {
      console.error("Failed to fetch enabled files", error);
      return [];
    }
  };

  const fetchFiles = async (latestEnabledFiles?: string[]) => {
    try {
      const enabled = Array.isArray(latestEnabledFiles) ? latestEnabledFiles : await fetchEnabledFiles();
      // 使用 core-files API 获取根目录核心文件
      const fileList = await workspaceFilesApi.listCore(workspaceId);
      const sortedFiles = sortFilesByEnabled(fileList as unknown as MarkdownFile[], enabled);
      setFiles(sortedFiles);
      if (fileList.length > 0) {
        setWorkspacePath(getParentDir(fileList[0].path));
      } else {
        setWorkspacePath("");
      }
    } catch (error) {
      console.error("Failed to fetch files", error);
      message.error("加载文件列表失败");
    }
  };

  const handleFileClick = async (file: MarkdownFile) => {
    if (file.filename === "MEMORY.md") {
      if (expandedMemory && selectedFile?.filename === "MEMORY.md") {
        setExpandedMemory(false);
        return;
      } else {
        setExpandedMemory(true);
      }
    }
    setSelectedFile(file);
    setLoading(true);
    try {
      // 使用 core-files API 读取核心文件
      const data = await workspaceFilesApi.readCore(workspaceId, file.filename);
      setFileContent(data.content);
      setOriginalContent(data.content);
    } catch (error) {
      console.error("Failed to load file", error);
      message.error("加载文件失败");
    } finally {
      setLoading(false);
    }
  };

  const handleSave = async () => {
    if (!selectedFile) return;
    setLoading(true);
    try {
      // 使用 core-files API 保存核心文件
      await workspaceFilesApi.writeCore(workspaceId, selectedFile.filename, fileContent);
      setOriginalContent(fileContent);
      message.success("保存成功");
      fetchFiles();
    } catch (error) {
      console.error("Failed to save file", error);
      message.error("保存失败");
    } finally {
      setLoading(false);
    }
  };

  const handleReset = () => {
    setFileContent(originalContent);
  };

  const handleToggleFileEnabled = async (filename: string) => {
    const isEnabling = !enabledFiles.includes(filename);
    if (isEnabling && filename === "MEMORY.md") {
      message.warning("启用 MEMORY.md 会将所有记忆内容加载到系统提示中");
    }
    const newEnabledFiles = enabledFiles.includes(filename)
      ? enabledFiles.filter((f) => f !== filename)
      : [...enabledFiles, filename];
    try {
      await workspaceFilesApi.setSystemPromptFiles(workspaceId, newEnabledFiles);
      setEnabledFiles(newEnabledFiles);
      message.success("配置已更新");
    } catch (error) {
      console.error("Failed to update system prompt files", error);
      message.error("更新配置失败");
    }
  };

  const handleReorderFiles = async (newOrder: string[]) => {
    try {
      await workspaceFilesApi.setSystemPromptFiles(workspaceId, newOrder);
      setEnabledFiles(newOrder);
    } catch (error) {
      console.error("Failed to reorder files", error);
      message.error("更新文件顺序失败");
    }
  };

  useEffect(() => {
    const initializeData = async () => {
      const previouslySelectedFilename = selectedFile?.filename;
      setFileContent("");
      setOriginalContent("");
      setExpandedMemory(false);
      const enabled = await fetchEnabledFiles();
      // 使用 core-files API
      const fileList = await workspaceFilesApi.listCore(workspaceId);
      const sortedFiles = sortFilesByEnabled(fileList as unknown as MarkdownFile[], enabled);
      setFiles(sortedFiles);
      if (fileList.length > 0) {
        setWorkspacePath(getParentDir(fileList[0].path));
      } else {
        setWorkspacePath("");
      }
      const selectInitialFile = async () => {
        if (previouslySelectedFilename) {
          const sameFile = sortedFiles.find(
            (f) => f.filename === previouslySelectedFilename,
          );
          if (sameFile) {
            await handleFileClick(sameFile);
            return;
          }
        }
        if (sortedFiles.length > 0) {
          await handleFileClick(sortedFiles[0]);
        } else {
          setSelectedFile(null);
        }
      };
      await selectInitialFile();
    };
    initializeData();
  }, [workspaceId]);

  useEffect(() => {
    if (files.length > 0 && enabledFiles.length >= 0) {
      const sortedFiles = sortFilesByEnabled(files, enabledFiles);
      const orderChanged = sortedFiles.some((file, index) => file.filename !== files[index]?.filename);
      if (orderChanged) {
        setFiles(sortedFiles);
      }
    }
  }, [enabledFiles]);

  const hasChanges = fileContent !== originalContent;

  return {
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
  };
};
