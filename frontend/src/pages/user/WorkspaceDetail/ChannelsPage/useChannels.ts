import { useState, useEffect, useCallback, useMemo } from "react";
import { channelApi } from "../../../../api/channels";
import { useAuthStore } from "@/stores/authStore";

/** 非管理员在 IM 配置中仅可使用这些渠道（与后端 workspace_channels 一致） */
const NON_ADMIN_CHANNEL_KEYS = ["console", "wecom"] as const;

export function useChannels(workspaceId: string) {
  const isImChannelsAdmin = useAuthStore((s) => s.user?.role === "admin");
  const [channels, setChannels] = useState<
    Record<string, Record<string, unknown>>
  >({});
  const [channelTypes, setChannelTypes] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);

  const fetchChannels = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const [data, types] = await Promise.all([
        channelApi.listChannels(workspaceId),
        channelApi.listChannelTypes(workspaceId),
      ]);
      if (data)
        setChannels(data as unknown as Record<string, Record<string, unknown>>);
      if (types) setChannelTypes(types);
    } catch (error) {
      console.error("❌ Failed to load channels:", error);
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    fetchChannels();
  }, [fetchChannels]);

  // Built-in channels come first (in a fixed order), then custom channels
  const builtinOrder = useMemo(
    () => [
      "console",
      "dingtalk",
      "feishu",
      "imessage",
      "discord",
      "telegram",
      "qq",
      "matrix",
      "xiaoyi",
    ],
    [],
  );

  const orderedKeys = useMemo(() => {
    const keys = [
      ...builtinOrder.filter((k) => channelTypes.includes(k)),
      ...channelTypes.filter((k) => !builtinOrder.includes(k)),
    ];
    if (isImChannelsAdmin) return keys;
    return NON_ADMIN_CHANNEL_KEYS.filter((k) => channelTypes.includes(k));
  }, [builtinOrder, channelTypes, isImChannelsAdmin]);

  // Read isBuiltin from API response
  const isBuiltin = useCallback(
    (key: string) => Boolean(channels[key]?.isBuiltin),
    [channels],
  );

  return {
    channels,
    channelTypes,
    orderedKeys,
    isBuiltin,
    loading,
    fetchChannels,
    isImChannelsAdmin,
  };
}
