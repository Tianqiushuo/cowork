import { get, type RequestOptions } from '../../request';

export interface SysDictItem {
  name: string | null;
  value: string | null;
  remark: string | null;
}

export const sysDictApi = {
  listByTypeName: (typeName: string, opts?: RequestOptions) =>
    get<SysDictItem[]>(`/common/sys-dict?type_name=${encodeURIComponent(typeName)}`, opts),
};

const TEMPLATE_FORM_LAYER_TYPE = 'AI智能体应用分层';
const TEMPLATE_FORM_TAG_TYPE = 'AI智能体应用标签';

let cachedTemplateFormDicts: {
  categories: SysDictItem[];
  tags: SysDictItem[];
} | null = null;
let templateFormDictsPromise: Promise<{
  categories: SysDictItem[];
  tags: SysDictItem[];
}> | null = null;

/** 模板编辑表单用：应用分层 + 应用标签，全站缓存、单飞请求。 */
export function loadTemplateFormDictsOnce(): Promise<{
  categories: SysDictItem[];
  tags: SysDictItem[];
}> {
  if (cachedTemplateFormDicts) {
    return Promise.resolve(cachedTemplateFormDicts);
  }
  if (!templateFormDictsPromise) {
    templateFormDictsPromise = Promise.all([
      sysDictApi.listByTypeName(TEMPLATE_FORM_LAYER_TYPE),
      sysDictApi.listByTypeName(TEMPLATE_FORM_TAG_TYPE),
    ])
      .then(([categories, tags]) => {
        cachedTemplateFormDicts = { categories, tags };
        return cachedTemplateFormDicts;
      })
      .finally(() => {
        templateFormDictsPromise = null;
      });
  }
  return templateFormDictsPromise;
}

