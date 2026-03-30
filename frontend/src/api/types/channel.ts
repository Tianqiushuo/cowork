export interface ChannelConfig {
  [key: string]: {
    enabled: boolean;
    [param: string]: unknown;
  };
}
