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

