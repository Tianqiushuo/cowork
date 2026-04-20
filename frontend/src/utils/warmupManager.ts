const COOLDOWN_MS = 30_000;

const lastWarmupTime = new Map<number, number>();

/**
 * 触发 workspace 预热（带去重）。
 * 30 秒内对同一 workspace 不重复调用。
 * 配置变更后调用 invalidateWarmup() 清除记录，确保下次进入时重新预热。
 */
export function tryWarmup(
  workspaceId: number,
  warmupFn: (id: number) => Promise<unknown>,
): void {
  const now = Date.now();
  const last = lastWarmupTime.get(workspaceId) ?? 0;
  if (now - last < COOLDOWN_MS) return;
  lastWarmupTime.set(workspaceId, now);
  warmupFn(workspaceId).catch(() => {});
}

/**
 * 清除指定 workspace 的预热记录。
 * 在配置变更（模型/技能/MCP/运行配置）后调用，
 * 确保用户回到聊天页时重新触发预热。
 */
export function invalidateWarmup(workspaceId: number): void {
  lastWarmupTime.delete(workspaceId);
}
