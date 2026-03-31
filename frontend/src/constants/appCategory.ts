/**
 * 应用分类选项（用户端新建 Agent / 分享工作区与管理员模板编辑共用）
 */
export const APP_CATEGORY_VALUES = ['大市场', '供应链', '财经', '人资', '办公', '其他'] as const;

export type AppCategoryValue = (typeof APP_CATEGORY_VALUES)[number];
