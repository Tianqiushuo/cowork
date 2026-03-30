import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import type { Workspace } from '@/api/types';

interface WorkspaceState {
  currentWorkspaceId: number | null;
  currentWorkspace: Workspace | null;
  setCurrentWorkspace: (ws: Workspace) => void;
  clearWorkspace: () => void;
}

export const useWorkspaceStore = create<WorkspaceState>()(
  persist(
    (set) => ({
      currentWorkspaceId: null,
      currentWorkspace: null,
      setCurrentWorkspace: (ws) => set({ currentWorkspaceId: ws.id, currentWorkspace: ws }),
      clearWorkspace: () => set({ currentWorkspaceId: null, currentWorkspace: null }),
    }),
    { name: 'dc-workspace-storage' }
  )
);
