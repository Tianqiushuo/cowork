# 数据表结构参考

本文档包含 4 张 CRM 核心数据表的完整字段定义，供生成 SQL 时参考。

## 目录

1. [crm_project_info_t - 项目基础信息表](#1-crm_project_info_t---项目基础信息表)
2. [crm_customer_info_t - 客户基础信息表](#2-crm_customer_info_t---客户基础信息表)
3. [crm_channel_info_t - 渠道基础信息表](#3-crm_channel_info_t---渠道基础信息表)
4. [crm_follow_up_logs_t - 跟进日报表](#4-crm_follow_up_logs_t---跟进日报表)
5. [表间关联关系](#5-表间关联关系)

---

## 1. crm_project_info_t - 项目基础信息表

主键：`project_id`
索引：`customer_id`、`sales_user_code`

### 基础信息字段

| 字段名 | 类型 | 中文名 | 说明 |
|---|---|---|---|
| project_id | varchar(60) | 项目ID | 主键，如 P000001 |
| project_name | varchar(200) | 项目名称 | |
| project_abbr_name | varchar(100) | 项目简称 | |

### 组织架构字段

| 字段名 | 类型 | 中文名 | 说明 |
|---|---|---|---|
| region_code | varchar(20) | 大区编码 | |
| region_name | varchar(200) | 大区名称 | |
| office_code | varchar(20) | 办事处编码 | |
| office_name | varchar(200) | 办事处名称 | |
| group_code | varchar(20) | 小组编码 | |
| group_name | varchar(200) | 小组名称 | |

### 渠道与客户字段

| 字段名 | 类型 | 中文名 | 说明 |
|---|---|---|---|
| channel_id | varchar(60) | 渠道ID | 关联 crm_channel_info_t |
| channel_name | varchar(200) | 渠道名称 | |
| channel_level | varchar(20) | 渠道等级 | |
| customer_id | varchar(20) | 客户ID | 关联 crm_customer_info_t |
| customer_name | varchar(60) | 客户名称 | |

### 行业字段

| 字段名 | 类型 | 中文名 | 说明 |
|---|---|---|---|
| big_industry_code | varchar(20) | 大行业编码 | |
| big_industry_name | varchar(100) | 大行业名称 | |
| small_industry_code | varchar(20) | 小行业编码 | |
| small_industry_name | varchar(100) | 小行业名称 | |

### 时间与金额字段

| 字段名 | 类型 | 中文名 | 说明 |
|---|---|---|---|
| apply_date | datetime | 申请日期 | |
| advance_date | datetime | 预签日期 | |
| ship_date | datetime | 发货日期 | |
| advance_amount | decimal(20,4) | 预签金额 | |

### 人员字段

| 字段名 | 类型 | 中文名 | 说明 |
|---|---|---|---|
| sales_user_code | varchar(30) | 销售员编码 | |
| sales_user_name | varchar(30) | 销售员名称 | |
| channel_manager_code | varchar(30) | 渠道经理编码 | |
| channel_manager_name | varchar(30) | 渠道经理名称 | |
| product_manager_code | varchar(30) | 产品经理编码 | |
| product_manager_name | varchar(30) | 产品经理名称 | |

### 状态与进展字段

| 字段名 | 类型 | 中文名 | 说明 |
|---|---|---|---|
| project_status_code | varchar(20) | 项目状态编码 | 0=跟单中；1=已签约；2=已丢单；3=已失效 |
| project_status_name | varchar(100) | 项目状态名称 | |
| risk_status_code | varchar(20) | 风险状态编码 | |
| risk_status_name | varchar(100) | 风险状态名称 | |
| project_progress_code | varchar(20) | 项目进展编码 | |
| project_progress_name | varchar(100) | 项目进展名称 | |

### 标记字段（tinyint，1=是 0=否）

| 字段名 | 中文名 |
|---|---|
| is_operator_ict | 运营商ICT |
| is_multi_branch | 多分支 |
| is_prefecture_city | 是否地市 |
| is_xlink_project | X-LINK项目 |
| is_new_building | 新建大楼 |
| is_dedicated_person | 是否专人 |
| is_resigned | 是否离职 |
| is_sandbox_channel | 是否沙盘渠道 |
| is_visit_customer | 拜访客户 |
| is_poc | POC测试 |
| is_common_opportunity | 是否共性机会 |

### varchar 标记字段（'1'=是 '0'=否）

| 字段名 | 中文名 |
|---|---|
| is_general_agent | 是否总代 |
| is_contract_forecast | 是否合同预报 |
| is_ship_forecast | 是否发货预报 |
| is_city_leader_channel | 是否地市龙头 |
| is_quarter_retention | 季度保有 |

### 其他业务字段

| 字段名 | 类型 | 中文名 | 说明 |
|---|---|---|---|
| participation_level_code | varchar(20) | 参与程度编码 | |
| participation_level_name | varchar(100) | 参与程度名称 | |
| prefecture_city_name | varchar(200) | 地市名称 | |
| general_agent_channel_name | varchar(200) | 总代名称 | 竞争对手渠道 |
| lost_order_type_code | varchar(20) | 丢单类型编码 | |
| lost_order_type_name | varchar(200) | 丢单类型名称 | |
| parent_lost_order_type_code | varchar(20) | 父丢单类型编码 | |
| parent_lost_order_type_name | varchar(200) | 父丢单类型名称 | |
| lost_reason | varchar(2000) | 丢单原因 | |
| last_follow_time | datetime | 最后跟进时间 | |
| business_source | varchar(200) | 商机来源 | |
| industry_scene | varchar(200) | 行业场景 | |
| product_line_scene | varchar(200) | 产品线场景 | |
| sign_duration_days | int | 签约时长（天） | |
| unfollow_days | int | 未跟进天数 | |
| project_background | text | 项目来源和背景 | |
| risk_and_next_plan | text | 项目风险点及下一步工作计划 | |
| opportunity_point_name | varchar(200) | 机会点 | |
| project_begin_date | varchar(19) | 项目开始时间 | |
| project_end_date | varchar(19) | 项目结束时间 | |
| capital_budget | varchar(20) | 资金预算 | |
| driving_force | varchar(200) | 驱动力 | |
| ldr_clue_id | varchar(30) | LDR线索ID | |
| certify_customer_name | varchar(200) | 认证客户名称 | |
| scp_quote_code | varchar(100) | SCP报价单号 | |
| scp_quote_name | varchar(200) | SCP报价单名称 | |
| create_by | varchar(30) | 创建人 | |
| create_name | varchar(30) | 创建人名称 | |
| create_date | datetime | 创建时间 | |
| update_by | varchar(30) | 更新人 | |
| update_name | varchar(30) | 更新人名称 | |
| update_datetime | datetime | 更新时间 | |

---

## 2. crm_customer_info_t - 客户基础信息表

主键：`customer_id`
索引：`customer_name`、`province_code+city_code`、`province_name+city_name`、`region_code+office_code+group_code`、`region_name+office_name+group_name`、`customer_manager_code`、`customer_manager_name`、`certify_name`

| 字段名 | 类型 | 中文名 | 说明 |
|---|---|---|---|
| customer_id | varchar(20) | 客户ID | 主键 |
| customer_name | varchar(200) | 客户名称 | |
| region_code | varchar(20) | 大区编码 | |
| region_name | varchar(20) | 大区名称 | |
| office_code | varchar(20) | 办事处编码 | |
| office_name | varchar(20) | 办事处名称 | |
| group_code | varchar(20) | 小组编码 | |
| group_name | varchar(200) | 小组名称 | |
| certify_name | varchar(250) | 认证名称 | |
| certify_status_code | varchar(10) | 认证状态编码 | 1=已认证，3=未认证，4=无法认证 |
| certify_status_name | varchar(20) | 认证状态名称 | |
| customer_manager_code | varchar(30) | 客户经理编码 | |
| customer_manager_name | varchar(30) | 客户经理名称 | |
| product_manager_code | varchar(30) | 产品经理编码 | |
| product_manager_name | varchar(30) | 产品经理名称 | |
| customer_level_code | varchar(20) | 客户等级编码 | 1=公司级大客户；2=B类；3=C类；4=区域核心客户；5=中小客户；6=GKA；7=LKA；8=泛ka；9=普通客户 |
| customer_level_name | varchar(100) | 客户等级名称 | |
| province_code | varchar(20) | 省份编码 | |
| province_name | varchar(200) | 省份名称 | |
| city_code | varchar(20) | 市编码 | |
| city_name | varchar(200) | 市名称 | |
| district_code | varchar(20) | 区域编码 | |
| district_name | varchar(200) | 区域名称 | |
| address | varchar(250) | 地址 | |
| is_name_customer | tinyint(1) | 是否Name客户 | 1=是，0=否 |
| is_strategic_customer | tinyint(1) | 是否战略客户 | 1=是，0=否 |
| big_industry_code | varchar(20) | 大行业编码 | |
| big_industry_name | varchar(20) | 大行业名称 | |
| small_industry_code | varchar(20) | 小行业编码 | |
| small_industry_name | varchar(50) | 小行业名称 | |
| name_category | varchar(100) | Name类别 | |
| group_customer | varchar(20) | 集团客户 | |
| parent_group_customer_name | varchar(60) | 上级集团客户 | |
| status_flag | varchar(5) | 有效状态 | 1=启用，0=停用 |
| creater_by | varchar(30) | 创建人 | |
| creater_name | varchar(30) | 创建人名称 | |
| creater_date | varchar(19) | 创建时间 | |
| update_by | varchar(30) | 更新人 | |
| update_name | varchar(30) | 更新人名称 | |
| update_date | varchar(19) | 更新时间 | |

---

## 3. crm_channel_info_t - 渠道基础信息表

主键：`channel_id`
索引：`channel_name`、`province_code+city_code`、`province_name+city_name`、`region_code+office_code+group_code`、`region_name+office_name+group_name`、`channel_manager_code`、`channel_manager_name`

| 字段名 | 类型 | 中文名 | 说明 |
|---|---|---|---|
| channel_id | varchar(20) | 渠道ID | 主键 |
| channel_name | varchar(60) | 渠道名称 | |
| channel_abbreviation | varchar(500) | 渠道简称 | |
| certify_name | varchar(250) | 认证名称 | |
| certify_status_code | tinyint(1) | 认证状态编码 | 1=已认证，3=未认证，4=无法认证 |
| certify_status_name | varchar(20) | 认证状态名称 | |
| region_code | varchar(20) | 大区编码 | |
| region_name | varchar(20) | 大区名称 | |
| office_code | varchar(20) | 办事处编码 | |
| office_name | varchar(20) | 办事处名称 | |
| group_code | varchar(20) | 小组编码 | |
| group_name | varchar(200) | 小组名称 | |
| channel_manager_code | varchar(30) | 渠道经理编码 | |
| channel_manager_name | varchar(30) | 渠道经理名称 | |
| is_dedicated_person | tinyint(1) | 是否专人 | 1=是，0=否 |
| entry_date | datetime | 入职时间 | |
| big_industry_code | varchar(20) | 大行业编码 | |
| big_industry_name | varchar(20) | 大行业名称 | |
| small_industry_code | varchar(20) | 小行业编码 | |
| small_industry_name | varchar(50) | 小行业名称 | |
| big_industry_two_code | varchar(20) | 大行业2编码 | |
| big_industry_two_name | varchar(20) | 大行业2名称 | |
| small_industry_two_code | varchar(20) | 小行业2编码 | |
| small_industry_two_name | varchar(50) | 小行业2名称 | |
| channel_type_code | varchar(20) | 渠道类型编码 | |
| channel_type_name | varchar(20) | 渠道类型名称 | |
| is_signed | tinyint(1) | 是否签约 | 1=是，0=否 |
| channel_level_code | varchar(20) | 渠道等级编码 | |
| channel_level_name | varchar(20) | 渠道等级名称 | |
| channel_relation_code | varchar(100) | 渠道关系编码 | |
| channel_relation_name | varchar(100) | 渠道关系名称 | |
| channel_discount | varchar(50) | 渠道折扣 | |
| advance_signed_date | varchar(19) | 预签日期 | |
| signed_expire_date | varchar(19) | 签约到期日期 | |
| smb_channel_level_code | varchar(100) | SMB渠道级别编码 | |
| smb_channel_level_name | varchar(100) | SMB渠道级别名称 | |
| smb_discount | varchar(50) | SMB折扣 | |
| smb_signed_expire_date | varchar(19) | SMB签约到期日期 | |
| is_channel_sandbox | tinyint(1) | 是否渠道沙盘 | 1=是，0=否 |
| is_channel_report_open | tinyint(1) | 是否开通渠道报备 | 1=是，0=否 |
| is_high_value_channel | tinyint(1) | 是否高价值渠道 | 1=是，0=否 |
| province_code | varchar(20) | 省份编码 | |
| province_name | varchar(20) | 省份名称 | |
| city_code | varchar(20) | 市编码 | |
| city_name | varchar(20) | 市名称 | |
| district_code | varchar(20) | 区域编码 | |
| district_name | varchar(20) | 区域名称 | |
| address | varchar(255) | 地址 | |
| is_new_weak_electric | tinyint(1) | 是否弱电新建 | 1=是，0=否 |
| is_city_leader | tinyint(1) | 是否地市龙头 | 1=是，0=否 |
| unfollow_days | int | 未跟进天数 | |
| main_product_code | varchar(100) | 主营产品编码 | |
| main_product_name | varchar(100) | 主营产品名称 | |
| business_type_code | varchar(100) | 业务类型编码 | |
| business_type_name | varchar(100) | 业务类型 | |
| sale_mode_code | varchar(100) | 销售模式编码 | |
| sale_mode_name | varchar(100) | 销售模式名称 | |
| project_leader_type_code | varchar(100) | 项目主导编码 | |
| project_leader_type_name | varchar(100) | 项目主导名称 | |
| cooperation_leader_type_code | varchar(100) | 合作主导编码 | |
| cooperation_leader_type_name | varchar(100) | 合作主导名称 | |
| annual_sales_code | varchar(100) | 年销售额编码 | |
| annual_sales_name | varchar(100) | 年销售额名称 | |
| cooperation_type_code | varchar(100) | 合作类别编码 | |
| cooperation_type_name | varchar(100) | 合作类别名称 | |
| cooperation_stage_code | varchar(100) | 合作阶段编码 | |
| cooperation_stage_name | varchar(100) | 合作阶段名称 | |
| upstream_distributor | varchar(60) | 上游经销商 | |
| is_potential_platinum | tinyint(1) | 潜在白金 | 1=是，0=否 |
| is_public_account | tinyint(1) | 是否公共账号 | 1=是，0=否 |
| ai_lead_count | int | AI线索数量 | |
| channel_tag | varchar(200) | 渠道标签 | |
| status_flag | tinyint(1) | 有效状态 | 1=启用，0=停用 |
| creater_by | varchar(30) | 创建人 | |
| creater_name | varchar(30) | 创建人名称 | |
| creater_date | varchar(19) | 创建时间 | |
| update_by | varchar(30) | 更新人 | |
| update_name | varchar(30) | 更新人名称 | |
| update_date | varchar(19) | 更新时间 | |

---

## 4. crm_follow_up_logs_t - 跟进日报表

主键：`log_id`

| 字段名 | 类型 | 中文名 | 说明 |
|---|---|---|---|
| log_id | varchar(50) | 日报ID | 主键 |
| source_code | int | 来源编码 | |
| source_name | varchar(50) | 来源名称 | |
| log_type_code | int | 日报类型编码 | |
| log_type_name | varchar(30) | 日报类型名称 | |
| customer_id | varchar(20) | 客户ID | 关联 crm_customer_info_t |
| channel_id | varchar(20) | 渠道ID | 关联 crm_channel_info_t |
| product_id | varchar(20) | 项目ID | 关联 crm_project_info_t.project_id |
| log_date | date | 日报时间 | |
| work_plan | varchar(2000) | 工作计划 | |
| work_result | varchar(4000) | 工作结果 | |
| remark | varchar(2000) | 备注 | |
| creater_by | varchar(30) | 创建人 | |
| creater_name | varchar(30) | 创建人名称 | |
| creater_date | datetime | 创建时间 | |

---

## 5. 表间关联关系

```
crm_project_info_t.customer_id  ←→  crm_customer_info_t.customer_id
crm_project_info_t.channel_id   ←→  crm_channel_info_t.channel_id
crm_follow_up_logs_t.customer_id ←→  crm_customer_info_t.customer_id
crm_follow_up_logs_t.channel_id  ←→  crm_channel_info_t.channel_id
crm_follow_up_logs_t.product_id  ←→  crm_project_info_t.project_id
```

注意：日报表中的项目关联字段名为 `product_id`（而非 `project_id`），JOIN 时需要写成：
```sql
crm_follow_up_logs_t.product_id = crm_project_info_t.project_id
```
