# 데이터 사전 (실제 DB에서 자동 생성)

## 사용자·권한

### accounts_datascope

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| scope | character varying(4) | 아니오 | 'OWN'::character varying |
| user_id | bigint | 아니오 |  |

제약:

- `ck_data_scope` CHECK (((scope)::text = ANY ((ARRAY['OWN'::character varying, 'DEPT'::character varying, 'ALL'::character varying])::text[])))
- `accounts_datascope_user_id_e61d347c_fk_accounts_user_id` FOREIGN KEY (user_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `accounts_datascope_user_id_key` UNIQUE (user_id)

### accounts_department

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| code | character varying(20) | 아니오 |  |
| name | character varying(100) | 아니오 |  |
| is_active | boolean | 아니오 | true |
| parent_id | bigint | 예 |  |
| head_id | bigint | 예 |  |

제약:

- `ck_dept_not_own_parent` CHECK ((NOT ((parent_id = id) AND (parent_id IS NOT NULL))))
- `accounts_department_head_id_d5b22056_fk_accounts_user_id` FOREIGN KEY (head_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `accounts_department_parent_id_1cf3cf29_fk_accounts_` FOREIGN KEY (parent_id) REFERENCES accounts_department(id) DEFERRABLE INITIALLY DEFERRED
- `accounts_department_code_key` UNIQUE (code)

인덱스:

- `accounts_department_code_ca047dbc_like` btree (code varchar_pattern_ops)
- `accounts_department_head_id_d5b22056` btree (head_id)
- `accounts_department_parent_id_1cf3cf29` btree (parent_id)

### accounts_user

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| password | character varying(128) | 아니오 |  |
| last_login | timestamp with time zone | 예 |  |
| is_superuser | boolean | 아니오 |  |
| username | character varying(150) | 아니오 |  |
| first_name | character varying(150) | 아니오 |  |
| last_name | character varying(150) | 아니오 |  |
| email | character varying(254) | 아니오 |  |
| is_staff | boolean | 아니오 |  |
| is_active | boolean | 아니오 |  |
| date_joined | timestamp with time zone | 아니오 |  |
| employee_no | character varying(20) | 예 |  |
| position_code | character varying(30) | 아니오 |  |
| retired_at | date | 예 |  |
| department_id | bigint | 예 |  |

제약:

- `accounts_user_department_id_8dc06840_fk_accounts_department_id` FOREIGN KEY (department_id) REFERENCES accounts_department(id) DEFERRABLE INITIALLY DEFERRED
- `accounts_user_employee_no_key` UNIQUE (employee_no)
- `accounts_user_username_key` UNIQUE (username)

인덱스:

- `accounts_user_department_id_8dc06840` btree (department_id)
- `accounts_user_employee_no_d3e7a8d1_like` btree (employee_no varchar_pattern_ops)
- `accounts_user_username_6088629e_like` btree (username varchar_pattern_ops)

### accounts_user_groups

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| user_id | bigint | 아니오 |  |
| group_id | integer | 아니오 |  |

제약:

- `accounts_user_groups_group_id_bd11a704_fk_auth_group_id` FOREIGN KEY (group_id) REFERENCES auth_group(id) DEFERRABLE INITIALLY DEFERRED
- `accounts_user_groups_user_id_52b62117_fk_accounts_user_id` FOREIGN KEY (user_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `accounts_user_groups_user_id_group_id_59c0b32f_uniq` UNIQUE (user_id, group_id)

인덱스:

- `accounts_user_groups_group_id_bd11a704` btree (group_id)
- `accounts_user_groups_user_id_52b62117` btree (user_id)

### accounts_user_user_permissions

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| user_id | bigint | 아니오 |  |
| permission_id | integer | 아니오 |  |

제약:

- `accounts_user_user_p_permission_id_113bb443_fk_auth_perm` FOREIGN KEY (permission_id) REFERENCES auth_permission(id) DEFERRABLE INITIALLY DEFERRED
- `accounts_user_user_p_user_id_e4f0a161_fk_accounts_` FOREIGN KEY (user_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `accounts_user_user_permi_user_id_permission_id_2ab516c2_uniq` UNIQUE (user_id, permission_id)

인덱스:

- `accounts_user_user_permissions_permission_id_113bb443` btree (permission_id)
- `accounts_user_user_permissions_user_id_e4f0a161` btree (user_id)

## 공통

### common_auditlog

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| action | character varying(30) | 아니오 |  |
| table | character varying(60) | 아니오 |  |
| row_id | bigint | 아니오 |  |
| before | jsonb | 예 |  |
| after | jsonb | 예 |  |
| at | timestamp with time zone | 아니오 |  |
| ip | inet | 예 |  |
| actor_id | bigint | 예 |  |

제약:

- `common_auditlog_actor_id_b5d8ed35_fk_accounts_user_id` FOREIGN KEY (actor_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED

인덱스:

- `common_auditlog_actor_id_b5d8ed35` btree (actor_id)
- `ix_audit_at` btree (at)
- `ix_audit_row` btree ("table", row_id)

### common_commoncode

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| code | character varying(30) | 아니오 |  |
| name | character varying(100) | 아니오 |  |
| sort | smallint | 아니오 | 0 |
| is_active | boolean | 아니오 | true |
| group_id | bigint | 아니오 |  |

제약:

- `common_commoncode_sort_check` CHECK ((sort >= 0))
- `common_commoncode_group_id_f03ebcee_fk_common_co` FOREIGN KEY (group_id) REFERENCES common_commoncodegroup(id) DEFERRABLE INITIALLY DEFERRED
- `uq_common_code` UNIQUE (group_id, code)

인덱스:

- `common_commoncode_group_id_f03ebcee` btree (group_id)

### common_commoncodegroup

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| code | character varying(30) | 아니오 |  |
| name | character varying(100) | 아니오 |  |

제약:

- `common_commoncodegroup_code_key` UNIQUE (code)

인덱스:

- `common_commoncodegroup_code_41772c20_like` btree (code varchar_pattern_ops)

### common_docsequence

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| doc_type | character varying(10) | 아니오 |  |
| year | smallint | 아니오 |  |
| last_no | integer | 아니오 | 0 |

제약:

- `common_docsequence_last_no_check` CHECK ((last_no >= 0))
- `common_docsequence_year_check` CHECK ((year >= 0))
- `uq_doc_sequence` UNIQUE (doc_type, year)

### common_requestkey

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| key | character varying(64) | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |

제약:

- `common_requestkey_key_key` UNIQUE (key)

인덱스:

- `common_requestkey_key_b9ac9cd0_like` btree (key varchar_pattern_ops)

### common_uploadbatch

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| file_name | character varying(200) | 아니오 |  |
| sha256 | character varying(64) | 아니오 |  |
| as_of | date | 아니오 |  |
| rows | jsonb | 아니오 |  |
| status | character varying(10) | 아니오 | 'PREVIEW'::character varying |
| created_at | timestamp with time zone | 아니오 |  |
| confirmed_at | timestamp with time zone | 예 |  |
| created_by_id | bigint | 아니오 |  |

제약:

- `ck_upload_status` CHECK (((status)::text = ANY ((ARRAY['PREVIEW'::character varying, 'CONFIRMED'::character varying])::text[])))
- `common_uploadbatch_created_by_id_bb6e22d9_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED

인덱스:

- `common_uploadbatch_created_by_id_bb6e22d9` btree (created_by_id)
- `uq_upload_confirmed` btree (sha256) WHERE ((status)::text = 'CONFIRMED'::text)

## 기준 정보

### masters_item

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| code | character varying(20) | 아니오 |  |
| name | character varying(100) | 아니오 |  |
| unit_code | character varying(10) | 아니오 |  |
| is_active | boolean | 아니오 | true |
| created_by_id | bigint | 예 |  |
| updated_by_id | bigint | 예 |  |
| category_id | bigint | 아니오 |  |
| stock_type | character varying(8) | 아니오 | 'GOODS'::character varying |

제약:

- `ck_item_stock_type` CHECK (((stock_type)::text = ANY ((ARRAY['GOODS'::character varying, 'MATERIAL'::character varying, 'PRODUCT'::character varying])::text[])))
- `masters_item_category_id_82f49192_fk_masters_itemcategory_id` FOREIGN KEY (category_id) REFERENCES masters_itemcategory(id) DEFERRABLE INITIALLY DEFERRED
- `masters_item_created_by_id_6a7014b3_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `masters_item_updated_by_id_1a1aaf6b_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `masters_item_code_key` UNIQUE (code)

인덱스:

- `masters_item_category_id_82f49192` btree (category_id)
- `masters_item_code_4359b80d_like` btree (code varchar_pattern_ops)
- `masters_item_created_by_id_6a7014b3` btree (created_by_id)
- `masters_item_updated_by_id_1a1aaf6b` btree (updated_by_id)

### masters_itemcategory

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| code | character varying(20) | 아니오 |  |
| name | character varying(100) | 아니오 |  |

제약:

- `masters_itemcategory_code_key` UNIQUE (code)

인덱스:

- `masters_itemcategory_code_590a6c75_like` btree (code varchar_pattern_ops)

### masters_partner

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| code | character varying(20) | 아니오 |  |
| name | character varying(100) | 아니오 |  |
| type | character varying(4) | 아니오 |  |
| biz_no | character varying(12) | 아니오 |  |
| is_active | boolean | 아니오 | true |
| created_by_id | bigint | 예 |  |
| updated_by_id | bigint | 예 |  |

제약:

- `ck_partner_type` CHECK (((type)::text = ANY ((ARRAY['BUY'::character varying, 'SELL'::character varying, 'BOTH'::character varying])::text[])))
- `masters_partner_created_by_id_fdd5b01c_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `masters_partner_updated_by_id_e1494f5b_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `masters_partner_code_key` UNIQUE (code)

인덱스:

- `masters_partner_code_d34d78fa_like` btree (code varchar_pattern_ops)
- `masters_partner_created_by_id_fdd5b01c` btree (created_by_id)
- `masters_partner_updated_by_id_e1494f5b` btree (updated_by_id)

### masters_partnerprice

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| kind | character varying(4) | 아니오 |  |
| price | bigint | 아니오 |  |
| period | daterange | 아니오 |  |
| created_by_id | bigint | 예 |  |
| item_id | bigint | 아니오 |  |
| partner_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |

제약:

- `ck_price_nonneg` CHECK ((price >= 0))
- `masters_partnerprice_created_by_id_9055ab9e_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `masters_partnerprice_item_id_64e553b0_fk_masters_item_id` FOREIGN KEY (item_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED
- `masters_partnerprice_partner_id_0d6ad81c_fk_masters_partner_id` FOREIGN KEY (partner_id) REFERENCES masters_partner(id) DEFERRABLE INITIALLY DEFERRED
- `masters_partnerprice_updated_by_id_b53f930e_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `ex_partner_price_period` EXCLUDE USING gist (partner_id WITH =, item_id WITH =, kind WITH =, period WITH &&)

인덱스:

- `masters_partnerprice_created_by_id_9055ab9e` btree (created_by_id)
- `masters_partnerprice_item_id_64e553b0` btree (item_id)
- `masters_partnerprice_partner_id_0d6ad81c` btree (partner_id)
- `masters_partnerprice_updated_by_id_b53f930e` btree (updated_by_id)

### masters_warehouse

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| code | character varying(20) | 아니오 |  |
| name | character varying(100) | 아니오 |  |
| is_active | boolean | 아니오 | true |

제약:

- `masters_warehouse_code_key` UNIQUE (code)

인덱스:

- `masters_warehouse_code_16f1c619_like` btree (code varchar_pattern_ops)

### masters_warehouseaccess

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| user_id | bigint | 아니오 |  |
| warehouse_id | bigint | 아니오 |  |

제약:

- `masters_warehouseacc_warehouse_id_915ca4d8_fk_masters_w` FOREIGN KEY (warehouse_id) REFERENCES masters_warehouse(id) DEFERRABLE INITIALLY DEFERRED
- `masters_warehouseaccess_user_id_be34c354_fk_accounts_user_id` FOREIGN KEY (user_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `uq_warehouse_access` UNIQUE (user_id, warehouse_id)

인덱스:

- `masters_warehouseaccess_user_id_be34c354` btree (user_id)
- `masters_warehouseaccess_warehouse_id_915ca4d8` btree (warehouse_id)

## 재고

### inventory_adjustmentline

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| qty | bigint | 아니오 |  |
| unit_cost | numeric(18,4) | 아니오 | 0 |
| amount | bigint | 아니오 | 0 |
| item_id | bigint | 아니오 |  |
| adjustment_id | bigint | 아니오 |  |

제약:

- `ck_adj_line_qty` CHECK ((NOT (qty = 0)))
- `inventory_adjustment_adjustment_id_0c3a0f44_fk_inventory` FOREIGN KEY (adjustment_id) REFERENCES inventory_stockadjustment(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_adjustmentline_item_id_8ed36e0d_fk_masters_item_id` FOREIGN KEY (item_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED

인덱스:

- `inventory_adjustmentline_adjustment_id_0c3a0f44` btree (adjustment_id)
- `inventory_adjustmentline_item_id_8ed36e0d` btree (item_id)

### inventory_assemblyline

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| qty | bigint | 아니오 |  |
| unit_cost | numeric(18,4) | 아니오 |  |
| amount | bigint | 아니오 |  |
| component_id | bigint | 아니오 |  |
| order_id | bigint | 아니오 |  |

제약:

- `ck_assembly_line_qty` CHECK ((qty > 0))
- `inventory_assemblyli_order_id_78450545_fk_inventory` FOREIGN KEY (order_id) REFERENCES inventory_assemblyorder(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_assemblyline_component_id_e253e15c_fk_masters_item_id` FOREIGN KEY (component_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED
- `uq_assembly_component` UNIQUE (order_id, component_id)

인덱스:

- `inventory_assemblyline_component_id_e253e15c` btree (component_id)
- `inventory_assemblyline_order_id_78450545` btree (order_id)

### inventory_assemblyorder

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| qty | bigint | 아니오 |  |
| work_date | date | 아니오 |  |
| status | character varying(10) | 아니오 | 'DRAFT'::character varying |
| amount | bigint | 아니오 | 0 |
| created_by_id | bigint | 예 |  |
| updated_by_id | bigint | 예 |  |
| warehouse_id | bigint | 아니오 |  |
| bom_id | bigint | 아니오 |  |

제약:

- `ck_assembly_qty` CHECK ((qty > 0))
- `ck_assembly_status` CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'DONE'::character varying, 'CANCELED'::character varying])::text[])))
- `inventory_assemblyor_created_by_id_1509a11c_fk_accounts_` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_assemblyor_updated_by_id_1fac3d53_fk_accounts_` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_assemblyor_warehouse_id_07360458_fk_masters_w` FOREIGN KEY (warehouse_id) REFERENCES masters_warehouse(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_assemblyorder_bom_id_99b4519f_fk_inventory_bom_id` FOREIGN KEY (bom_id) REFERENCES inventory_bom(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_assemblyorder_doc_no_key` UNIQUE (doc_no)

인덱스:

- `inventory_assemblyorder_bom_id_99b4519f` btree (bom_id)
- `inventory_assemblyorder_created_by_id_1509a11c` btree (created_by_id)
- `inventory_assemblyorder_doc_no_32250ab5_like` btree (doc_no varchar_pattern_ops)
- `inventory_assemblyorder_updated_by_id_1fac3d53` btree (updated_by_id)
- `inventory_assemblyorder_warehouse_id_07360458` btree (warehouse_id)

### inventory_bom

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| version | smallint | 아니오 |  |
| is_active | boolean | 아니오 | true |
| created_by_id | bigint | 예 |  |
| product_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |

제약:

- `inventory_bom_version_check` CHECK ((version >= 0))
- `inventory_bom_created_by_id_7b49dbc7_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_bom_product_id_9bd92076_fk_masters_item_id` FOREIGN KEY (product_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_bom_updated_by_id_9d0de61c_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `uq_bom_version` UNIQUE (product_id, version)

인덱스:

- `inventory_bom_created_by_id_7b49dbc7` btree (created_by_id)
- `inventory_bom_product_id_9bd92076` btree (product_id)
- `inventory_bom_updated_by_id_9d0de61c` btree (updated_by_id)
- `uq_bom_active` btree (product_id) WHERE is_active

### inventory_bomline

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| qty | bigint | 아니오 |  |
| bom_id | bigint | 아니오 |  |
| component_id | bigint | 아니오 |  |

제약:

- `ck_bom_qty` CHECK ((qty > 0))
- `inventory_bomline_bom_id_f9db4aa0_fk_inventory_bom_id` FOREIGN KEY (bom_id) REFERENCES inventory_bom(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_bomline_component_id_a968857f_fk_masters_item_id` FOREIGN KEY (component_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED
- `uq_bom_component` UNIQUE (bom_id, component_id)

인덱스:

- `inventory_bomline_bom_id_f9db4aa0` btree (bom_id)
- `inventory_bomline_component_id_a968857f` btree (component_id)

### inventory_returndoc

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| kind | character varying(8) | 아니오 |  |
| return_date | date | 아니오 |  |
| status | character varying(10) | 아니오 | 'DRAFT'::character varying |
| reason | character varying(200) | 아니오 |  |
| total | bigint | 아니오 | 0 |
| created_by_id | bigint | 예 |  |
| partner_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |
| warehouse_id | bigint | 아니오 |  |

제약:

- `ck_return_kind` CHECK (((kind)::text = ANY ((ARRAY['SALES'::character varying, 'PURCHASE'::character varying])::text[])))
- `inventory_returndoc_created_by_id_c31fa801_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_returndoc_partner_id_4a62d0c1_fk_masters_partner_id` FOREIGN KEY (partner_id) REFERENCES masters_partner(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_returndoc_updated_by_id_33575162_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_returndoc_warehouse_id_87db03f7_fk_masters_w` FOREIGN KEY (warehouse_id) REFERENCES masters_warehouse(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_returndoc_doc_no_key` UNIQUE (doc_no)

인덱스:

- `inventory_returndoc_created_by_id_c31fa801` btree (created_by_id)
- `inventory_returndoc_doc_no_e9b955be_like` btree (doc_no varchar_pattern_ops)
- `inventory_returndoc_partner_id_4a62d0c1` btree (partner_id)
- `inventory_returndoc_updated_by_id_33575162` btree (updated_by_id)
- `inventory_returndoc_warehouse_id_87db03f7` btree (warehouse_id)

### inventory_returnline

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| qty | bigint | 아니오 |  |
| price | bigint | 아니오 | 0 |
| unit_cost | numeric(18,4) | 아니오 | 0 |
| cost_amount | bigint | 아니오 | 0 |
| doc_id | bigint | 아니오 |  |
| item_id | bigint | 아니오 |  |
| receipt_line_id | bigint | 예 |  |
| shipment_line_id | bigint | 예 |  |

제약:

- `ck_return_line_qty` CHECK ((qty > 0))
- `ck_return_line_source` CHECK ((((shipment_line_id IS NOT NULL) AND (receipt_line_id IS NULL)) OR ((shipment_line_id IS NULL) AND (receipt_line_id IS NOT NULL))))
- `inventory_returnline_doc_id_edd068f7_fk_inventory_returndoc_id` FOREIGN KEY (doc_id) REFERENCES inventory_returndoc(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_returnline_item_id_f6c913b0_fk_masters_item_id` FOREIGN KEY (item_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_returnline_receipt_line_id_662976e5_fk_purchase_` FOREIGN KEY (receipt_line_id) REFERENCES purchase_receiptline(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_returnline_shipment_line_id_151ec1df_fk_sales_shi` FOREIGN KEY (shipment_line_id) REFERENCES sales_shipmentline(id) DEFERRABLE INITIALLY DEFERRED

인덱스:

- `inventory_returnline_doc_id_edd068f7` btree (doc_id)
- `inventory_returnline_item_id_f6c913b0` btree (item_id)
- `inventory_returnline_receipt_line_id_662976e5` btree (receipt_line_id)
- `inventory_returnline_shipment_line_id_151ec1df` btree (shipment_line_id)

### inventory_stockadjustment

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| adjust_date | date | 아니오 |  |
| reason_code | character varying(20) | 아니오 |  |
| memo | character varying(200) | 아니오 |  |
| status | character varying(10) | 아니오 | 'DRAFT'::character varying |
| created_by_id | bigint | 예 |  |
| updated_by_id | bigint | 예 |  |
| warehouse_id | bigint | 아니오 |  |

제약:

- `inventory_stockadjus_created_by_id_d3ef1412_fk_accounts_` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stockadjus_updated_by_id_2ac866ac_fk_accounts_` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stockadjus_warehouse_id_11cb04bf_fk_masters_w` FOREIGN KEY (warehouse_id) REFERENCES masters_warehouse(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stockadjustment_doc_no_key` UNIQUE (doc_no)

인덱스:

- `inventory_stockadjustment_created_by_id_d3ef1412` btree (created_by_id)
- `inventory_stockadjustment_doc_no_85d9eecc_like` btree (doc_no varchar_pattern_ops)
- `inventory_stockadjustment_updated_by_id_2ac866ac` btree (updated_by_id)
- `inventory_stockadjustment_warehouse_id_11cb04bf` btree (warehouse_id)

### inventory_stockbalance

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| qty | bigint | 아니오 | 0 |
| amount | bigint | 아니오 | 0 |
| avg_cost | numeric(18,4) | 아니오 | 0 |
| item_id | bigint | 아니오 |  |
| warehouse_id | bigint | 아니오 |  |

제약:

- `ck_stock_amount_nonneg` CHECK ((amount >= 0))
- `ck_stock_nonneg` CHECK ((qty >= 0))
- `inventory_stockbalan_warehouse_id_67bbc785_fk_masters_w` FOREIGN KEY (warehouse_id) REFERENCES masters_warehouse(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stockbalance_item_id_40ac5a92_fk_masters_item_id` FOREIGN KEY (item_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED
- `uq_stock_balance` UNIQUE (item_id, warehouse_id)

인덱스:

- `inventory_stockbalance_item_id_40ac5a92` btree (item_id)
- `inventory_stockbalance_warehouse_id_67bbc785` btree (warehouse_id)

### inventory_stockcount

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| count_date | date | 아니오 |  |
| status | character varying(10) | 아니오 | 'OPEN'::character varying |
| adjustment_id | bigint | 예 |  |
| created_by_id | bigint | 예 |  |
| updated_by_id | bigint | 예 |  |
| warehouse_id | bigint | 아니오 |  |

제약:

- `inventory_stockcount_adjustment_id_8995e4ef_fk_inventory` FOREIGN KEY (adjustment_id) REFERENCES inventory_stockadjustment(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stockcount_created_by_id_8cd48ecb_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stockcount_updated_by_id_fda6265a_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stockcount_warehouse_id_b3b8e640_fk_masters_w` FOREIGN KEY (warehouse_id) REFERENCES masters_warehouse(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stockcount_adjustment_id_key` UNIQUE (adjustment_id)
- `inventory_stockcount_doc_no_key` UNIQUE (doc_no)

인덱스:

- `inventory_stockcount_created_by_id_8cd48ecb` btree (created_by_id)
- `inventory_stockcount_doc_no_39d31f8f_like` btree (doc_no varchar_pattern_ops)
- `inventory_stockcount_updated_by_id_fda6265a` btree (updated_by_id)
- `inventory_stockcount_warehouse_id_b3b8e640` btree (warehouse_id)
- `uq_one_open_count_per_wh` btree (warehouse_id) WHERE ((status)::text = 'OPEN'::text)

### inventory_stockcountline

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| book_qty | bigint | 아니오 |  |
| counted_qty | bigint | 예 |  |
| count_id | bigint | 아니오 |  |
| item_id | bigint | 아니오 |  |

제약:

- `inventory_stockcount_count_id_9ae37af5_fk_inventory` FOREIGN KEY (count_id) REFERENCES inventory_stockcount(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stockcountline_item_id_db2e492d_fk_masters_item_id` FOREIGN KEY (item_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED
- `uq_count_item` UNIQUE (count_id, item_id)

인덱스:

- `inventory_stockcountline_count_id_9ae37af5` btree (count_id)
- `inventory_stockcountline_item_id_db2e492d` btree (item_id)

### inventory_stockledger

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| moved_at | timestamp with time zone | 아니오 |  |
| qty | bigint | 아니오 |  |
| unit_cost | numeric(18,4) | 아니오 |  |
| amount | bigint | 아니오 |  |
| balance_qty | bigint | 아니오 |  |
| balance_amount | bigint | 아니오 |  |
| source_type | character varying(7) | 아니오 |  |
| source_line_id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| created_by_id | bigint | 아니오 |  |
| item_id | bigint | 아니오 |  |
| warehouse_id | bigint | 아니오 |  |

제약:

- `ck_ledger_qty_nonzero` CHECK ((NOT (qty = 0)))
- `inventory_stockledge_created_by_id_8d0629c4_fk_accounts_` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stockledge_warehouse_id_12a16970_fk_masters_w` FOREIGN KEY (warehouse_id) REFERENCES masters_warehouse(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stockledger_item_id_529f37d6_fk_masters_item_id` FOREIGN KEY (item_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED
- `uq_ledger_source` UNIQUE (source_type, source_line_id)

인덱스:

- `inventory_stockledger_created_by_id_8d0629c4` btree (created_by_id)
- `inventory_stockledger_item_id_529f37d6` btree (item_id)
- `inventory_stockledger_warehouse_id_12a16970` btree (warehouse_id)
- `ix_ledger_item` btree (item_id, warehouse_id, id)
- `ix_ledger_moved_at` btree (moved_at)

### inventory_stockopening

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| qty | bigint | 아니오 |  |
| unit_cost | numeric(18,4) | 아니오 |  |
| posted | boolean | 아니오 | false |
| created_by_id | bigint | 예 |  |
| item_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |
| warehouse_id | bigint | 아니오 |  |

제약:

- `ck_opening_qty` CHECK ((qty > 0))
- `inventory_stockopeni_created_by_id_339d08a2_fk_accounts_` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stockopeni_updated_by_id_476e677b_fk_accounts_` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stockopeni_warehouse_id_68634a1e_fk_masters_w` FOREIGN KEY (warehouse_id) REFERENCES masters_warehouse(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stockopening_item_id_8f0119f5_fk_masters_item_id` FOREIGN KEY (item_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED
- `uq_stock_opening` UNIQUE (item_id, warehouse_id)

인덱스:

- `inventory_stockopening_created_by_id_339d08a2` btree (created_by_id)
- `inventory_stockopening_item_id_8f0119f5` btree (item_id)
- `inventory_stockopening_updated_by_id_476e677b` btree (updated_by_id)
- `inventory_stockopening_warehouse_id_68634a1e` btree (warehouse_id)

### inventory_stocktransfer

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| transfer_date | date | 아니오 |  |
| memo | character varying(200) | 아니오 |  |
| created_by_id | bigint | 예 |  |
| from_wh_id | bigint | 아니오 |  |
| to_wh_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |

제약:

- `ck_transfer_two_wh` CHECK ((NOT (from_wh_id = to_wh_id)))
- `inventory_stocktrans_created_by_id_4b71f1b5_fk_accounts_` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stocktrans_from_wh_id_b77f2813_fk_masters_w` FOREIGN KEY (from_wh_id) REFERENCES masters_warehouse(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stocktrans_to_wh_id_1e50fedc_fk_masters_w` FOREIGN KEY (to_wh_id) REFERENCES masters_warehouse(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stocktrans_updated_by_id_e2ef9605_fk_accounts_` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_stocktransfer_doc_no_key` UNIQUE (doc_no)

인덱스:

- `inventory_stocktransfer_created_by_id_4b71f1b5` btree (created_by_id)
- `inventory_stocktransfer_doc_no_d31beb37_like` btree (doc_no varchar_pattern_ops)
- `inventory_stocktransfer_from_wh_id_b77f2813` btree (from_wh_id)
- `inventory_stocktransfer_to_wh_id_1e50fedc` btree (to_wh_id)
- `inventory_stocktransfer_updated_by_id_e2ef9605` btree (updated_by_id)

### inventory_transferline

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| qty | bigint | 아니오 |  |
| unit_cost | numeric(18,4) | 아니오 |  |
| amount | bigint | 아니오 |  |
| item_id | bigint | 아니오 |  |
| transfer_id | bigint | 아니오 |  |

제약:

- `ck_transfer_line_qty` CHECK ((qty > 0))
- `inventory_transferli_transfer_id_81657792_fk_inventory` FOREIGN KEY (transfer_id) REFERENCES inventory_stocktransfer(id) DEFERRABLE INITIALLY DEFERRED
- `inventory_transferline_item_id_72b4d78b_fk_masters_item_id` FOREIGN KEY (item_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED

인덱스:

- `inventory_transferline_item_id_72b4d78b` btree (item_id)
- `inventory_transferline_transfer_id_81657792` btree (transfer_id)

## 구매

### purchase_purchaseorder

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| partner_name | character varying(100) | 아니오 |  |
| order_date | date | 아니오 |  |
| status | character varying(10) | 아니오 | 'DRAFT'::character varying |
| total | bigint | 아니오 | 0 |
| memo | character varying(200) | 아니오 |  |
| created_by_id | bigint | 예 |  |
| partner_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |
| dept_id | bigint | 예 |  |
| dept_name | character varying(100) | 아니오 |  |

제약:

- `ck_po_status` CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'SUBMITTED'::character varying, 'APPROVED'::character varying, 'REJECTED'::character varying, 'CLOSED'::character varying, 'CANCELED'::character varying])::text[])))
- `ck_po_total` CHECK ((total >= 0))
- `purchase_purchaseord_created_by_id_ffca6d75_fk_accounts_` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_purchaseord_dept_id_e8e29c24_fk_accounts_` FOREIGN KEY (dept_id) REFERENCES accounts_department(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_purchaseord_partner_id_483b0587_fk_masters_p` FOREIGN KEY (partner_id) REFERENCES masters_partner(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_purchaseord_updated_by_id_04896fe8_fk_accounts_` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_purchaseorder_doc_no_key` UNIQUE (doc_no)

인덱스:

- `ix_po_status_date` btree (status, order_date)
- `purchase_purchaseorder_created_by_id_ffca6d75` btree (created_by_id)
- `purchase_purchaseorder_dept_id_e8e29c24` btree (dept_id)
- `purchase_purchaseorder_doc_no_c53191bd_like` btree (doc_no varchar_pattern_ops)
- `purchase_purchaseorder_partner_id_483b0587` btree (partner_id)
- `purchase_purchaseorder_updated_by_id_04896fe8` btree (updated_by_id)

### purchase_purchaseorderline

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| line_no | smallint | 아니오 |  |
| item_name | character varying(100) | 아니오 |  |
| unit_code | character varying(10) | 아니오 |  |
| qty | bigint | 아니오 |  |
| price | bigint | 아니오 |  |
| amount | bigint | 아니오 |  |
| received_qty | bigint | 아니오 | 0 |
| item_id | bigint | 아니오 |  |
| order_id | bigint | 아니오 |  |
| request_line_id | bigint | 예 |  |

제약:

- `ck_po_line_amount` CHECK ((amount = (qty * price)))
- `ck_po_line_price` CHECK ((price >= 0))
- `ck_po_line_qty` CHECK ((qty > 0))
- `ck_po_line_received` CHECK (((received_qty >= 0) AND (received_qty <= qty)))
- `purchase_purchaseorderline_line_no_check` CHECK ((line_no >= 0))
- `purchase_purchaseord_order_id_ed8129c4_fk_purchase_` FOREIGN KEY (order_id) REFERENCES purchase_purchaseorder(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_purchaseord_request_line_id_76fdf2de_fk_purchase_` FOREIGN KEY (request_line_id) REFERENCES purchase_purchaserequestline(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_purchaseorderline_item_id_688062d2_fk_masters_item_id` FOREIGN KEY (item_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED
- `uq_po_line` UNIQUE (order_id, line_no)

인덱스:

- `purchase_purchaseorderline_item_id_688062d2` btree (item_id)
- `purchase_purchaseorderline_order_id_ed8129c4` btree (order_id)
- `purchase_purchaseorderline_request_line_id_76fdf2de` btree (request_line_id)

### purchase_purchaserequest

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| dept_name | character varying(100) | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| request_date | date | 아니오 |  |
| need_by | date | 예 |  |
| status | character varying(10) | 아니오 | 'DRAFT'::character varying |
| est_total | bigint | 아니오 | 0 |
| memo | character varying(200) | 아니오 |  |
| created_by_id | bigint | 예 |  |
| dept_id | bigint | 예 |  |
| updated_by_id | bigint | 예 |  |

제약:

- `ck_pr_est_total` CHECK ((est_total >= 0))
- `ck_pr_status` CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'SUBMITTED'::character varying, 'APPROVED'::character varying, 'REJECTED'::character varying, 'CLOSED'::character varying, 'CANCELED'::character varying])::text[])))
- `purchase_purchasereq_created_by_id_b6b39778_fk_accounts_` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_purchasereq_dept_id_461b700a_fk_accounts_` FOREIGN KEY (dept_id) REFERENCES accounts_department(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_purchasereq_updated_by_id_0f3b2851_fk_accounts_` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_purchaserequest_doc_no_key` UNIQUE (doc_no)

인덱스:

- `purchase_purchaserequest_created_by_id_b6b39778` btree (created_by_id)
- `purchase_purchaserequest_dept_id_461b700a` btree (dept_id)
- `purchase_purchaserequest_doc_no_f0894356_like` btree (doc_no varchar_pattern_ops)
- `purchase_purchaserequest_updated_by_id_0f3b2851` btree (updated_by_id)

### purchase_purchaserequestline

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| line_no | smallint | 아니오 |  |
| item_name | character varying(100) | 아니오 |  |
| qty | bigint | 아니오 |  |
| est_price | bigint | 아니오 |  |
| ordered_qty | bigint | 아니오 | 0 |
| item_id | bigint | 아니오 |  |
| request_id | bigint | 아니오 |  |

제약:

- `ck_pr_line_ordered` CHECK (((ordered_qty >= 0) AND (ordered_qty <= qty)))
- `ck_pr_line_qty` CHECK ((qty > 0))
- `purchase_purchaserequestline_line_no_check` CHECK ((line_no >= 0))
- `purchase_purchasereq_item_id_a0894683_fk_masters_i` FOREIGN KEY (item_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_purchasereq_request_id_b19d6d15_fk_purchase_` FOREIGN KEY (request_id) REFERENCES purchase_purchaserequest(id) DEFERRABLE INITIALLY DEFERRED
- `uq_pr_line` UNIQUE (request_id, line_no)

인덱스:

- `purchase_purchaserequestline_item_id_a0894683` btree (item_id)
- `purchase_purchaserequestline_request_id_b19d6d15` btree (request_id)

### purchase_receipt

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| received_date | date | 아니오 |  |
| status | character varying(10) | 아니오 | 'DRAFT'::character varying |
| total | bigint | 아니오 | 0 |
| created_by_id | bigint | 예 |  |
| order_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |
| warehouse_id | bigint | 아니오 |  |

제약:

- `ck_receipt_status` CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'CONFIRMED'::character varying, 'CANCELED'::character varying])::text[])))
- `purchase_receipt_created_by_id_7bc35fc4_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_receipt_order_id_8dca5cb6_fk_purchase_purchaseorder_id` FOREIGN KEY (order_id) REFERENCES purchase_purchaseorder(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_receipt_updated_by_id_b23cf90d_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_receipt_warehouse_id_b2e2eb9b_fk_masters_warehouse_id` FOREIGN KEY (warehouse_id) REFERENCES masters_warehouse(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_receipt_doc_no_key` UNIQUE (doc_no)

인덱스:

- `purchase_receipt_created_by_id_7bc35fc4` btree (created_by_id)
- `purchase_receipt_doc_no_8e7bb014_like` btree (doc_no varchar_pattern_ops)
- `purchase_receipt_order_id_8dca5cb6` btree (order_id)
- `purchase_receipt_updated_by_id_b23cf90d` btree (updated_by_id)
- `purchase_receipt_warehouse_id_b2e2eb9b` btree (warehouse_id)

### purchase_receiptline

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| qty | bigint | 아니오 |  |
| unit_cost | bigint | 아니오 |  |
| amount | bigint | 아니오 |  |
| returned_qty | bigint | 아니오 | 0 |
| item_id | bigint | 아니오 |  |
| order_line_id | bigint | 아니오 |  |
| receipt_id | bigint | 아니오 |  |

제약:

- `ck_receipt_line_qty` CHECK ((qty > 0))
- `ck_receipt_line_returned` CHECK (((returned_qty >= 0) AND (returned_qty <= qty)))
- `purchase_receiptline_item_id_22cce48c_fk_masters_item_id` FOREIGN KEY (item_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_receiptline_order_line_id_0931c67f_fk_purchase_` FOREIGN KEY (order_line_id) REFERENCES purchase_purchaseorderline(id) DEFERRABLE INITIALLY DEFERRED
- `purchase_receiptline_receipt_id_4adc6d63_fk_purchase_receipt_id` FOREIGN KEY (receipt_id) REFERENCES purchase_receipt(id) DEFERRABLE INITIALLY DEFERRED

인덱스:

- `purchase_receiptline_item_id_22cce48c` btree (item_id)
- `purchase_receiptline_order_line_id_0931c67f` btree (order_line_id)
- `purchase_receiptline_receipt_id_4adc6d63` btree (receipt_id)

## 판매

### sales_salesorder

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| partner_name | character varying(100) | 아니오 |  |
| order_date | date | 아니오 |  |
| status | character varying(10) | 아니오 | 'DRAFT'::character varying |
| total | bigint | 아니오 | 0 |
| memo | character varying(200) | 아니오 |  |
| created_by_id | bigint | 예 |  |
| partner_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |
| dept_id | bigint | 예 |  |
| dept_name | character varying(100) | 아니오 |  |

제약:

- `ck_so_status` CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'CONFIRMED'::character varying, 'CLOSED'::character varying, 'CANCELED'::character varying])::text[])))
- `ck_so_total` CHECK ((total >= 0))
- `sales_salesorder_created_by_id_0700fb7b_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `sales_salesorder_dept_id_d26c3d67_fk_accounts_department_id` FOREIGN KEY (dept_id) REFERENCES accounts_department(id) DEFERRABLE INITIALLY DEFERRED
- `sales_salesorder_partner_id_30547abb_fk_masters_partner_id` FOREIGN KEY (partner_id) REFERENCES masters_partner(id) DEFERRABLE INITIALLY DEFERRED
- `sales_salesorder_updated_by_id_563d1b41_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `sales_salesorder_doc_no_key` UNIQUE (doc_no)

인덱스:

- `ix_so_status_date` btree (status, order_date)
- `sales_salesorder_created_by_id_0700fb7b` btree (created_by_id)
- `sales_salesorder_dept_id_d26c3d67` btree (dept_id)
- `sales_salesorder_doc_no_de00e2cf_like` btree (doc_no varchar_pattern_ops)
- `sales_salesorder_partner_id_30547abb` btree (partner_id)
- `sales_salesorder_updated_by_id_563d1b41` btree (updated_by_id)

### sales_salesorderline

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| line_no | smallint | 아니오 |  |
| item_name | character varying(100) | 아니오 |  |
| unit_code | character varying(10) | 아니오 |  |
| qty | bigint | 아니오 |  |
| price | bigint | 아니오 |  |
| amount | bigint | 아니오 |  |
| shipped_qty | bigint | 아니오 | 0 |
| item_id | bigint | 아니오 |  |
| order_id | bigint | 아니오 |  |

제약:

- `ck_so_line_amount` CHECK ((amount = (qty * price)))
- `ck_so_line_price` CHECK ((price >= 0))
- `ck_so_line_qty` CHECK ((qty > 0))
- `ck_so_line_shipped` CHECK (((shipped_qty >= 0) AND (shipped_qty <= qty)))
- `sales_salesorderline_line_no_check` CHECK ((line_no >= 0))
- `sales_salesorderline_item_id_9fc6ab03_fk_masters_item_id` FOREIGN KEY (item_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED
- `sales_salesorderline_order_id_4af104f3_fk_sales_salesorder_id` FOREIGN KEY (order_id) REFERENCES sales_salesorder(id) DEFERRABLE INITIALLY DEFERRED
- `uq_so_line` UNIQUE (order_id, line_no)

인덱스:

- `sales_salesorderline_item_id_9fc6ab03` btree (item_id)
- `sales_salesorderline_order_id_4af104f3` btree (order_id)

### sales_shipment

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| shipped_date | date | 아니오 |  |
| status | character varying(10) | 아니오 | 'DRAFT'::character varying |
| total | bigint | 아니오 | 0 |
| created_by_id | bigint | 예 |  |
| order_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |
| warehouse_id | bigint | 아니오 |  |

제약:

- `ck_shipment_status` CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'CONFIRMED'::character varying, 'CANCELED'::character varying])::text[])))
- `sales_shipment_created_by_id_c193e149_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `sales_shipment_order_id_28b5d052_fk_sales_salesorder_id` FOREIGN KEY (order_id) REFERENCES sales_salesorder(id) DEFERRABLE INITIALLY DEFERRED
- `sales_shipment_updated_by_id_8dafd360_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `sales_shipment_warehouse_id_af0215ea_fk_masters_warehouse_id` FOREIGN KEY (warehouse_id) REFERENCES masters_warehouse(id) DEFERRABLE INITIALLY DEFERRED
- `sales_shipment_doc_no_key` UNIQUE (doc_no)

인덱스:

- `sales_shipment_created_by_id_c193e149` btree (created_by_id)
- `sales_shipment_doc_no_472b411f_like` btree (doc_no varchar_pattern_ops)
- `sales_shipment_order_id_28b5d052` btree (order_id)
- `sales_shipment_updated_by_id_8dafd360` btree (updated_by_id)
- `sales_shipment_warehouse_id_af0215ea` btree (warehouse_id)

### sales_shipmentline

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| qty | bigint | 아니오 |  |
| unit_cost | numeric(18,4) | 아니오 |  |
| amount | bigint | 아니오 |  |
| returned_qty | bigint | 아니오 | 0 |
| item_id | bigint | 아니오 |  |
| order_line_id | bigint | 아니오 |  |
| shipment_id | bigint | 아니오 |  |

제약:

- `ck_shipment_line_qty` CHECK ((qty > 0))
- `ck_shipment_line_returned` CHECK (((returned_qty >= 0) AND (returned_qty <= qty)))
- `sales_shipmentline_item_id_5b07fdd7_fk_masters_item_id` FOREIGN KEY (item_id) REFERENCES masters_item(id) DEFERRABLE INITIALLY DEFERRED
- `sales_shipmentline_order_line_id_84e8ec71_fk_sales_sal` FOREIGN KEY (order_line_id) REFERENCES sales_salesorderline(id) DEFERRABLE INITIALLY DEFERRED
- `sales_shipmentline_shipment_id_a93452f0_fk_sales_shipment_id` FOREIGN KEY (shipment_id) REFERENCES sales_shipment(id) DEFERRABLE INITIALLY DEFERRED

인덱스:

- `sales_shipmentline_item_id_5b07fdd7` btree (item_id)
- `sales_shipmentline_order_line_id_84e8ec71` btree (order_line_id)
- `sales_shipmentline_shipment_id_a93452f0` btree (shipment_id)

## 결재

### approval_approvalcc

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| doc_id | bigint | 아니오 |  |
| user_id | bigint | 아니오 |  |

제약:

- `approval_approvalcc_doc_id_0b7b7828_fk_approval_approvaldoc_id` FOREIGN KEY (doc_id) REFERENCES approval_approvaldoc(id) DEFERRABLE INITIALLY DEFERRED
- `approval_approvalcc_user_id_cf6b0892_fk_accounts_user_id` FOREIGN KEY (user_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `uq_approval_cc` UNIQUE (doc_id, user_id)

인덱스:

- `approval_approvalcc_doc_id_0b7b7828` btree (doc_id)
- `approval_approvalcc_user_id_cf6b0892` btree (user_id)

### approval_approvaldoc

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| title | character varying(200) | 아니오 |  |
| status | character varying(12) | 아니오 | 'IN_PROGRESS'::character varying |
| current_step | smallint | 아니오 |  |
| created_by_id | bigint | 예 |  |
| drafter_id | bigint | 아니오 |  |
| order_id | bigint | 예 |  |
| updated_by_id | bigint | 예 |  |
| kind | character varying(10) | 아니오 | 'PO'::character varying |
| expense_id | bigint | 예 |  |
| request_id | bigint | 예 |  |
| overtime_id | bigint | 예 |  |
| leave_id | bigint | 예 |  |

제약:

- `approval_approvaldoc_current_step_check` CHECK ((current_step >= 0))
- `ck_approval_one_target` CHECK ((num_nonnulls(order_id, request_id, expense_id, overtime_id, leave_id) = 1))
- `ck_approval_status` CHECK (((status)::text = ANY ((ARRAY['IN_PROGRESS'::character varying, 'APPROVED'::character varying, 'REJECTED'::character varying, 'RECALLED'::character varying])::text[])))
- `ck_approval_target` CHECK (((((kind)::text = 'PO'::text) AND (order_id IS NOT NULL)) OR (((kind)::text = 'PR'::text) AND (request_id IS NOT NULL)) OR ((expense_id IS NOT NULL) AND ((kind)::text = 'EX'::text)) OR (((kind)::text = 'OT'::text) AND (overtime_id IS NOT NULL)) OR (((kind)::text = 'LV'::text) AND (leave_id IS NOT NULL))))
- `approval_approvaldoc_created_by_id_f1b59d73_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `approval_approvaldoc_drafter_id_d0edc2a7_fk_accounts_user_id` FOREIGN KEY (drafter_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `approval_approvaldoc_expense_id_acb36422_fk_finance_expense_id` FOREIGN KEY (expense_id) REFERENCES finance_expense(id) DEFERRABLE INITIALLY DEFERRED
- `approval_approvaldoc_leave_id_f6a9b3d2_fk_hr_leaverequest_id` FOREIGN KEY (leave_id) REFERENCES hr_leaverequest(id) DEFERRABLE INITIALLY DEFERRED
- `approval_approvaldoc_order_id_71c3ee46_fk_purchase_` FOREIGN KEY (order_id) REFERENCES purchase_purchaseorder(id) DEFERRABLE INITIALLY DEFERRED
- `approval_approvaldoc_overtime_id_c5419fe8_fk_hr_overti` FOREIGN KEY (overtime_id) REFERENCES hr_overtimerequest(id) DEFERRABLE INITIALLY DEFERRED
- `approval_approvaldoc_request_id_e4eaba63_fk_purchase_` FOREIGN KEY (request_id) REFERENCES purchase_purchaserequest(id) DEFERRABLE INITIALLY DEFERRED
- `approval_approvaldoc_updated_by_id_8284f6e6_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED

인덱스:

- `approval_approvaldoc_created_by_id_f1b59d73` btree (created_by_id)
- `approval_approvaldoc_drafter_id_d0edc2a7` btree (drafter_id)
- `approval_approvaldoc_expense_id_acb36422` btree (expense_id)
- `approval_approvaldoc_leave_id_f6a9b3d2` btree (leave_id)
- `approval_approvaldoc_order_id_71c3ee46` btree (order_id)
- `approval_approvaldoc_overtime_id_c5419fe8` btree (overtime_id)
- `approval_approvaldoc_request_id_e4eaba63` btree (request_id)
- `approval_approvaldoc_updated_by_id_8284f6e6` btree (updated_by_id)
- `uq_one_open_approval_per_ex` btree (expense_id) WHERE ((status)::text = 'IN_PROGRESS'::text)
- `uq_one_open_approval_per_lv` btree (leave_id) WHERE ((status)::text = 'IN_PROGRESS'::text)
- `uq_one_open_approval_per_ot` btree (overtime_id) WHERE ((status)::text = 'IN_PROGRESS'::text)
- `uq_one_open_approval_per_po` btree (order_id) WHERE ((status)::text = 'IN_PROGRESS'::text)
- `uq_one_open_approval_per_pr` btree (request_id) WHERE ((status)::text = 'IN_PROGRESS'::text)

### approval_approvalhistory

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| action | character varying(10) | 아니오 |  |
| comment | character varying(200) | 아니오 |  |
| at | timestamp with time zone | 아니오 |  |
| actor_id | bigint | 아니오 |  |
| doc_id | bigint | 아니오 |  |

제약:

- `approval_approvalhis_doc_id_432d8bbf_fk_approval_` FOREIGN KEY (doc_id) REFERENCES approval_approvaldoc(id) DEFERRABLE INITIALLY DEFERRED
- `approval_approvalhistory_actor_id_654ad842_fk_accounts_user_id` FOREIGN KEY (actor_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED

인덱스:

- `approval_approvalhistory_actor_id_654ad842` btree (actor_id)
- `approval_approvalhistory_doc_id_432d8bbf` btree (doc_id)

### approval_approvalline

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| step | smallint | 아니오 |  |
| status | character varying(8) | 아니오 | 'WAITING'::character varying |
| acted_at | timestamp with time zone | 예 |  |
| comment | character varying(200) | 아니오 |  |
| approver_id | bigint | 아니오 |  |
| doc_id | bigint | 아니오 |  |
| acted_by_id | bigint | 예 |  |

제약:

- `approval_approvalline_step_check` CHECK ((step >= 0))
- `approval_approvallin_doc_id_364ee502_fk_approval_` FOREIGN KEY (doc_id) REFERENCES approval_approvaldoc(id) DEFERRABLE INITIALLY DEFERRED
- `approval_approvalline_acted_by_id_620c85ba_fk_accounts_user_id` FOREIGN KEY (acted_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `approval_approvalline_approver_id_05605155_fk_accounts_user_id` FOREIGN KEY (approver_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `uq_approval_step` UNIQUE (doc_id, step)

인덱스:

- `approval_approvalline_acted_by_id_620c85ba` btree (acted_by_id)
- `approval_approvalline_approver_id_05605155` btree (approver_id)
- `approval_approvalline_doc_id_364ee502` btree (doc_id)

### approval_approvalrule

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| kind | character varying(10) | 아니오 |  |
| min_amount | bigint | 아니오 |  |
| max_amount | bigint | 예 |  |
| name | character varying(50) | 아니오 |  |
| is_active | boolean | 아니오 |  |

제약:

- `ck_rule_amount` CHECK (((max_amount IS NULL) OR (max_amount > min_amount)))

### approval_approvalrulestep

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| step | smallint | 아니오 |  |
| who | character varying(10) | 아니오 |  |
| rule_id | bigint | 아니오 |  |
| user_id | bigint | 예 |  |

제약:

- `approval_approvalrulestep_step_check` CHECK ((step >= 0))
- `ck_rule_step_who` CHECK ((((user_id IS NOT NULL) AND ((who)::text = 'USER'::text)) OR ((user_id IS NULL) AND ((who)::text = ANY ((ARRAY['TEAM_HEAD'::character varying, 'UPPER_HEAD'::character varying])::text[])))))
- `approval_approvalrul_rule_id_ff12e3f5_fk_approval_` FOREIGN KEY (rule_id) REFERENCES approval_approvalrule(id) DEFERRABLE INITIALLY DEFERRED
- `approval_approvalrulestep_user_id_713611f9_fk_accounts_user_id` FOREIGN KEY (user_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `uq_rule_step` UNIQUE (rule_id, step)

인덱스:

- `approval_approvalrulestep_rule_id_ff12e3f5` btree (rule_id)
- `approval_approvalrulestep_user_id_713611f9` btree (user_id)

### approval_attachment

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| file | character varying(100) | 아니오 |  |
| original_name | character varying(200) | 아니오 |  |
| size | bigint | 아니오 |  |
| uploaded_at | timestamp with time zone | 아니오 |  |
| doc_id | bigint | 아니오 |  |
| uploader_id | bigint | 아니오 |  |

제약:

- `approval_attachment_doc_id_3b2bcc9c_fk_approval_approvaldoc_id` FOREIGN KEY (doc_id) REFERENCES approval_approvaldoc(id) DEFERRABLE INITIALLY DEFERRED
- `approval_attachment_uploader_id_4bd4eb87_fk_accounts_user_id` FOREIGN KEY (uploader_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED

인덱스:

- `approval_attachment_doc_id_3b2bcc9c` btree (doc_id)
- `approval_attachment_uploader_id_4bd4eb87` btree (uploader_id)

### approval_delegation

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| period | daterange | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| delegate_id | bigint | 아니오 |  |
| owner_id | bigint | 아니오 |  |

제약:

- `ck_delegation_not_self` CHECK ((NOT (owner_id = delegate_id)))
- `approval_delegation_delegate_id_2543c2b1_fk_accounts_user_id` FOREIGN KEY (delegate_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `approval_delegation_owner_id_453be244_fk_accounts_user_id` FOREIGN KEY (owner_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `ex_delegation_period` EXCLUDE USING gist (owner_id WITH =, period WITH &&)

인덱스:

- `approval_delegation_delegate_id_2543c2b1` btree (delegate_id)
- `approval_delegation_owner_id_453be244` btree (owner_id)

## 재무

### finance_expense

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| dept_name | character varying(100) | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| expense_date | date | 아니오 |  |
| title | character varying(100) | 아니오 |  |
| amount | bigint | 아니오 |  |
| status | character varying(10) | 아니오 | 'DRAFT'::character varying |
| created_by_id | bigint | 예 |  |
| dept_id | bigint | 예 |  |
| payee_id | bigint | 아니오 |  |
| payment_id | bigint | 예 |  |
| updated_by_id | bigint | 예 |  |
| account_code | character varying(10) | 아니오 | '830'::character varying |

제약:

- `ck_expense_amount` CHECK ((amount > 0))
- `ck_expense_paid` CHECK ((((payment_id IS NOT NULL) AND ((status)::text = 'PAID'::text)) OR ((NOT ((status)::text = 'PAID'::text)) AND (payment_id IS NULL))))
- `ck_expense_status` CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'SUBMITTED'::character varying, 'APPROVED'::character varying, 'REJECTED'::character varying, 'PAID'::character varying, 'CANCELED'::character varying])::text[])))
- `finance_expense_created_by_id_913042dd_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `finance_expense_dept_id_6bf1e513_fk_accounts_department_id` FOREIGN KEY (dept_id) REFERENCES accounts_department(id) DEFERRABLE INITIALLY DEFERRED
- `finance_expense_payee_id_7fdbf530_fk_masters_partner_id` FOREIGN KEY (payee_id) REFERENCES masters_partner(id) DEFERRABLE INITIALLY DEFERRED
- `finance_expense_payment_id_2cdb2303_fk_finance_payment_id` FOREIGN KEY (payment_id) REFERENCES finance_payment(id) DEFERRABLE INITIALLY DEFERRED
- `finance_expense_updated_by_id_04ce506e_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `finance_expense_doc_no_key` UNIQUE (doc_no)
- `finance_expense_payment_id_key` UNIQUE (payment_id)

인덱스:

- `finance_expense_created_by_id_913042dd` btree (created_by_id)
- `finance_expense_dept_id_6bf1e513` btree (dept_id)
- `finance_expense_doc_no_59825467_like` btree (doc_no varchar_pattern_ops)
- `finance_expense_payee_id_7fdbf530` btree (payee_id)
- `finance_expense_updated_by_id_04ce506e` btree (updated_by_id)

### finance_partneropeningbalance

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| kind | character varying(4) | 아니오 |  |
| amount | bigint | 아니오 |  |
| as_of | date | 아니오 |  |
| created_by_id | bigint | 예 |  |
| partner_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |

제약:

- `finance_partneropeni_created_by_id_930077b2_fk_accounts_` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `finance_partneropeni_partner_id_5ae8fc0e_fk_masters_p` FOREIGN KEY (partner_id) REFERENCES masters_partner(id) DEFERRABLE INITIALLY DEFERRED
- `finance_partneropeni_updated_by_id_97756229_fk_accounts_` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `uq_partner_opening` UNIQUE (partner_id, kind)

인덱스:

- `finance_partneropeningbalance_created_by_id_930077b2` btree (created_by_id)
- `finance_partneropeningbalance_partner_id_5ae8fc0e` btree (partner_id)
- `finance_partneropeningbalance_updated_by_id_97756229` btree (updated_by_id)

### finance_payment

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| kind | character varying(3) | 아니오 |  |
| paid_date | date | 아니오 |  |
| amount | bigint | 아니오 |  |
| method_code | character varying(10) | 아니오 | 'BANK'::character varying |
| allocated | bigint | 아니오 | 0 |
| memo | character varying(200) | 아니오 |  |
| created_by_id | bigint | 예 |  |
| partner_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |
| purpose | character varying(8) | 아니오 | 'TRADE'::character varying |
| refund_of_id | bigint | 예 |  |
| refunded | bigint | 아니오 | 0 |

제약:

- `ck_payment_allocated` CHECK (((allocated >= 0) AND (allocated <= amount)))
- `ck_payment_amount` CHECK ((amount > 0))
- `ck_payment_purpose` CHECK (((((purpose)::text = 'TRADE'::text) AND (refund_of_id IS NULL)) OR ((allocated = 0) AND ((kind)::text = 'OUT'::text) AND ((purpose)::text = 'EXPENSE'::text) AND (refund_of_id IS NULL) AND (refunded = 0)) OR ((allocated = 0) AND ((purpose)::text = 'REFUND'::text) AND (refund_of_id IS NOT NULL) AND (refunded = 0))))
- `ck_payment_refunded` CHECK (((refunded >= 0) AND (refunded <= (amount - allocated))))
- `finance_payment_created_by_id_d7a8491e_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `finance_payment_partner_id_0f3a305c_fk_masters_partner_id` FOREIGN KEY (partner_id) REFERENCES masters_partner(id) DEFERRABLE INITIALLY DEFERRED
- `finance_payment_refund_of_id_bc0fe123_fk_finance_payment_id` FOREIGN KEY (refund_of_id) REFERENCES finance_payment(id) DEFERRABLE INITIALLY DEFERRED
- `finance_payment_updated_by_id_447739da_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `finance_payment_doc_no_key` UNIQUE (doc_no)

인덱스:

- `finance_payment_created_by_id_d7a8491e` btree (created_by_id)
- `finance_payment_doc_no_f8388107_like` btree (doc_no varchar_pattern_ops)
- `finance_payment_partner_id_0f3a305c` btree (partner_id)
- `finance_payment_refund_of_id_bc0fe123` btree (refund_of_id)
- `finance_payment_updated_by_id_447739da` btree (updated_by_id)

### finance_paymentallocation

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| amount | bigint | 아니오 |  |
| payment_id | bigint | 아니오 |  |
| voucher_id | bigint | 아니오 |  |
| alloc_date | date | 예 |  |
| reverses_id | bigint | 예 |  |

제약:

- `ck_alloc_amount` CHECK ((((amount > 0) AND (reverses_id IS NULL)) OR ((amount < 0) AND (reverses_id IS NOT NULL))))
- `finance_paymentalloc_payment_id_239cff1e_fk_finance_p` FOREIGN KEY (payment_id) REFERENCES finance_payment(id) DEFERRABLE INITIALLY DEFERRED
- `finance_paymentalloc_reverses_id_0ae94d0d_fk_finance_p` FOREIGN KEY (reverses_id) REFERENCES finance_paymentallocation(id) DEFERRABLE INITIALLY DEFERRED
- `finance_paymentalloc_voucher_id_2c86f967_fk_finance_t` FOREIGN KEY (voucher_id) REFERENCES finance_tradevoucher(id) DEFERRABLE INITIALLY DEFERRED
- `finance_paymentallocation_reverses_id_key` UNIQUE (reverses_id)

인덱스:

- `finance_paymentallocation_payment_id_239cff1e` btree (payment_id)
- `finance_paymentallocation_voucher_id_2c86f967` btree (voucher_id)

### finance_periodclose

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| yyyymm | character varying(6) | 아니오 |  |
| closed_at | timestamp with time zone | 아니오 |  |
| closed_by_id | bigint | 아니오 |  |
| kind | character varying(8) | 아니오 | 'TRADE'::character varying |

제약:

- `ck_period_close_kind` CHECK (((kind)::text = ANY ((ARRAY['TRADE'::character varying, 'ATTEND'::character varying, 'PAYROLL'::character varying, 'BOOKS'::character varying])::text[])))
- `finance_periodclose_closed_by_id_1cacf396_fk_accounts_user_id` FOREIGN KEY (closed_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `uq_period_close` UNIQUE (yyyymm, kind)

인덱스:

- `finance_periodclose_closed_by_id_1cacf396` btree (closed_by_id)

### finance_tradevoucher

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| kind | character varying(8) | 아니오 |  |
| voucher_date | date | 아니오 |  |
| source_type | character varying(10) | 아니오 |  |
| source_id | bigint | 아니오 |  |
| supply_amount | bigint | 아니오 |  |
| vat | bigint | 아니오 |  |
| total | bigint | 아니오 |  |
| paid | bigint | 아니오 | 0 |
| created_by_id | bigint | 예 |  |
| partner_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |

제약:

- `ck_voucher_paid` CHECK ((((total >= 0) AND (paid >= 0) AND (paid <= total)) OR ((total < 0) AND (paid <= 0) AND (paid >= total))))
- `ck_voucher_total` CHECK ((total = (supply_amount + vat)))
- `finance_tradevoucher_created_by_id_7cc14e1b_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `finance_tradevoucher_partner_id_63cf59aa_fk_masters_partner_id` FOREIGN KEY (partner_id) REFERENCES masters_partner(id) DEFERRABLE INITIALLY DEFERRED
- `finance_tradevoucher_updated_by_id_f41e497e_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `finance_tradevoucher_doc_no_key` UNIQUE (doc_no)
- `uq_voucher_source` UNIQUE (source_type, source_id)

인덱스:

- `finance_tradevoucher_created_by_id_7cc14e1b` btree (created_by_id)
- `finance_tradevoucher_doc_no_8c01caae_like` btree (doc_no varchar_pattern_ops)
- `finance_tradevoucher_partner_id_63cf59aa` btree (partner_id)
- `finance_tradevoucher_updated_by_id_f41e497e` btree (updated_by_id)
- `ix_voucher_partner` btree (partner_id, kind, voucher_date)

## 회계

### accounting_account

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| code | character varying(10) | 아니오 |  |
| name | character varying(50) | 아니오 |  |
| type | character varying(6) | 아니오 |  |
| is_active | boolean | 아니오 | true |

제약:

- `ck_account_type` CHECK (((type)::text = ANY ((ARRAY['ASSET'::character varying, 'LIAB'::character varying, 'EQUITY'::character varying, 'REV'::character varying, 'EXP'::character varying])::text[])))
- `accounting_account_code_key` UNIQUE (code)

인덱스:

- `accounting_account_code_3531831c_like` btree (code varchar_pattern_ops)

### accounting_booksetup

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | smallint | 아니오 |  |
| start_date | date | 아니오 |  |
| opening_id | bigint | 아니오 |  |

제약:

- `accounting_booksetup_id_check` CHECK ((id >= 0))
- `ck_book_setup_single` CHECK ((id = 1))
- `accounting_booksetup_opening_id_8a2bcfd6_fk_accountin` FOREIGN KEY (opening_id) REFERENCES accounting_journalentry(id) DEFERRABLE INITIALLY DEFERRED
- `accounting_booksetup_opening_id_key` UNIQUE (opening_id)

### accounting_journalentry

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| entry_date | date | 아니오 |  |
| status | character varying(6) | 아니오 | 'DRAFT'::character varying |
| source_type | character varying(12) | 아니오 | 'MANUAL'::character varying |
| source_id | bigint | 예 |  |
| memo | character varying(200) | 아니오 |  |
| created_by_id | bigint | 예 |  |
| reverses_id | bigint | 예 |  |
| updated_by_id | bigint | 예 |  |

제약:

- `ck_je_status` CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'POSTED'::character varying])::text[])))
- `accounting_journalen_created_by_id_60f500e8_fk_accounts_` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `accounting_journalen_reverses_id_5974c67c_fk_accountin` FOREIGN KEY (reverses_id) REFERENCES accounting_journalentry(id) DEFERRABLE INITIALLY DEFERRED
- `accounting_journalen_updated_by_id_5ae3e802_fk_accounts_` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `tr_je_balanced` TRIGGER DEFERRABLE INITIALLY DEFERRED
- `accounting_journalentry_doc_no_key` UNIQUE (doc_no)
- `accounting_journalentry_reverses_id_key` UNIQUE (reverses_id)

인덱스:

- `accounting_journalentry_created_by_id_60f500e8` btree (created_by_id)
- `accounting_journalentry_doc_no_9efaca43_like` btree (doc_no varchar_pattern_ops)
- `accounting_journalentry_updated_by_id_5ae3e802` btree (updated_by_id)
- `ix_je_date` btree (entry_date)
- `uq_je_one_opening` btree (source_type) WHERE ((reverses_id IS NULL) AND ((source_type)::text = 'OPENING'::text))
- `uq_je_source` btree (source_type, source_id) WHERE ((reverses_id IS NULL) AND (source_id IS NOT NULL))

### accounting_journalline

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| debit | bigint | 아니오 |  |
| credit | bigint | 아니오 |  |
| memo | character varying(100) | 아니오 |  |
| account_id | bigint | 아니오 |  |
| entry_id | bigint | 아니오 |  |
| partner_id | bigint | 예 |  |

제약:

- `ck_jl_one_side` CHECK ((((debit > 0) AND (credit = 0)) OR ((debit = 0) AND (credit > 0))))
- `accounting_journalli_account_id_2355bfed_fk_accountin` FOREIGN KEY (account_id) REFERENCES accounting_account(id) DEFERRABLE INITIALLY DEFERRED
- `accounting_journalli_entry_id_a1a8fdef_fk_accountin` FOREIGN KEY (entry_id) REFERENCES accounting_journalentry(id) DEFERRABLE INITIALLY DEFERRED
- `accounting_journalli_partner_id_f353b8a7_fk_masters_p` FOREIGN KEY (partner_id) REFERENCES masters_partner(id) DEFERRABLE INITIALLY DEFERRED
- `tr_jl_balanced` TRIGGER DEFERRABLE INITIALLY DEFERRED

인덱스:

- `accounting_journalline_account_id_2355bfed` btree (account_id)
- `accounting_journalline_entry_id_a1a8fdef` btree (entry_id)
- `accounting_journalline_partner_id_f353b8a7` btree (partner_id)
- `ix_jl_account` btree (account_id, entry_id)

## 인사·근태

### hr_dailyattendance

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| work_date | date | 아니오 |  |
| is_workday | boolean | 아니오 |  |
| first_in | timestamp with time zone | 예 |  |
| last_out | timestamp with time zone | 예 |  |
| regular | integer | 아니오 |  |
| short | integer | 아니오 |  |
| overtime | integer | 아니오 |  |
| night | integer | 아니오 |  |
| holiday | integer | 아니오 |  |
| holiday_over8 | integer | 아니오 |  |
| computed_at | timestamp with time zone | 아니오 |  |
| employee_id | bigint | 아니오 |  |
| leave | integer | 아니오 |  |

제약:

- `ck_daily_regular` CHECK ((regular <= 480))
- `hr_dailyattendance_holiday_check` CHECK ((holiday >= 0))
- `hr_dailyattendance_holiday_over8_check` CHECK ((holiday_over8 >= 0))
- `hr_dailyattendance_leave_check` CHECK ((leave >= 0))
- `hr_dailyattendance_night_check` CHECK ((night >= 0))
- `hr_dailyattendance_overtime_check` CHECK ((overtime >= 0))
- `hr_dailyattendance_regular_check` CHECK ((regular >= 0))
- `hr_dailyattendance_short_check` CHECK ((short >= 0))
- `hr_dailyattendance_employee_id_f0e5fb9c_fk_hr_employee_id` FOREIGN KEY (employee_id) REFERENCES hr_employee(id) DEFERRABLE INITIALLY DEFERRED
- `uq_daily_attendance` UNIQUE (employee_id, work_date)

인덱스:

- `hr_dailyattendance_employee_id_f0e5fb9c` btree (employee_id)

### hr_deptassignment

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| period | daterange | 아니오 |  |
| created_by_id | bigint | 예 |  |
| department_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |
| employee_id | bigint | 아니오 |  |

제약:

- `hr_deptassignment_created_by_id_78725ae7_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `hr_deptassignment_department_id_b272b9a6_fk_accounts_` FOREIGN KEY (department_id) REFERENCES accounts_department(id) DEFERRABLE INITIALLY DEFERRED
- `hr_deptassignment_employee_id_f1b8afa1_fk_hr_employee_id` FOREIGN KEY (employee_id) REFERENCES hr_employee(id) DEFERRABLE INITIALLY DEFERRED
- `hr_deptassignment_updated_by_id_a8352dce_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `ex_assignment_period` EXCLUDE USING gist (employee_id WITH =, period WITH &&)

인덱스:

- `hr_deptassignment_created_by_id_78725ae7` btree (created_by_id)
- `hr_deptassignment_department_id_b272b9a6` btree (department_id)
- `hr_deptassignment_employee_id_f1b8afa1` btree (employee_id)
- `hr_deptassignment_updated_by_id_a8352dce` btree (updated_by_id)

### hr_employee

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| emp_no | character varying(20) | 아니오 |  |
| name | character varying(50) | 아니오 |  |
| position_code | character varying(30) | 아니오 |  |
| hire_date | date | 아니오 |  |
| retire_date | date | 예 |  |
| created_by_id | bigint | 예 |  |
| updated_by_id | bigint | 예 |  |
| user_id | bigint | 예 |  |
| schedule_id | bigint | 아니오 |  |

제약:

- `ck_employee_dates` CHECK (((retire_date IS NULL) OR (retire_date >= hire_date)))
- `hr_employee_created_by_id_563f7f03_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `hr_employee_schedule_id_d3aaffc2_fk_hr_workschedule_id` FOREIGN KEY (schedule_id) REFERENCES hr_workschedule(id) DEFERRABLE INITIALLY DEFERRED
- `hr_employee_updated_by_id_72b1581f_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `hr_employee_user_id_0b2d424f_fk_accounts_user_id` FOREIGN KEY (user_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `hr_employee_emp_no_key` UNIQUE (emp_no)
- `hr_employee_user_id_key` UNIQUE (user_id)

인덱스:

- `hr_employee_created_by_id_563f7f03` btree (created_by_id)
- `hr_employee_emp_no_b1268aae_like` btree (emp_no varchar_pattern_ops)
- `hr_employee_schedule_id_d3aaffc2` btree (schedule_id)
- `hr_employee_updated_by_id_72b1581f` btree (updated_by_id)

### hr_holiday

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| day | date | 아니오 |  |
| name | character varying(50) | 아니오 |  |
| kind | character varying(8) | 아니오 |  |

제약:

- `ck_holiday_kind` CHECK (((kind)::text = ANY ((ARRAY['PUBLIC'::character varying, 'COMPANY'::character varying])::text[])))
- `hr_holiday_day_key` UNIQUE (day)

### hr_leavegrant

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| kind | character varying(8) | 아니오 |  |
| grant_date | date | 아니오 |  |
| expire_date | date | 아니오 |  |
| days | numeric(4,1) | 아니오 |  |
| note | character varying(100) | 아니오 |  |
| employee_id | bigint | 아니오 |  |

제약:

- `ck_leave_grant_days` CHECK ((days >= (0)::numeric))
- `ck_leave_grant_expire` CHECK ((expire_date > grant_date))
- `hr_leavegrant_employee_id_020b0cfd_fk_hr_employee_id` FOREIGN KEY (employee_id) REFERENCES hr_employee(id) DEFERRABLE INITIALLY DEFERRED
- `uq_leave_grant` UNIQUE (employee_id, kind, grant_date)

인덱스:

- `hr_leavegrant_employee_id_020b0cfd` btree (employee_id)

### hr_leaveofabsence

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| period | daterange | 아니오 |  |
| reason | character varying(100) | 아니오 |  |
| created_by_id | bigint | 예 |  |
| employee_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |

제약:

- `hr_leaveofabsence_created_by_id_1a409591_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `hr_leaveofabsence_employee_id_82835396_fk_hr_employee_id` FOREIGN KEY (employee_id) REFERENCES hr_employee(id) DEFERRABLE INITIALLY DEFERRED
- `hr_leaveofabsence_updated_by_id_607ad2f0_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `ex_absence_period` EXCLUDE USING gist (employee_id WITH =, period WITH &&)

인덱스:

- `hr_leaveofabsence_created_by_id_1a409591` btree (created_by_id)
- `hr_leaveofabsence_employee_id_82835396` btree (employee_id)
- `hr_leaveofabsence_updated_by_id_607ad2f0` btree (updated_by_id)

### hr_leaverequest

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| start_date | date | 아니오 |  |
| end_date | date | 아니오 |  |
| unit | character varying(3) | 아니오 |  |
| days | numeric(4,1) | 아니오 |  |
| reason | character varying(200) | 아니오 |  |
| status | character varying(10) | 아니오 | 'DRAFT'::character varying |
| created_by_id | bigint | 예 |  |
| employee_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |

제약:

- `ck_leave_dates` CHECK ((end_date >= start_date))
- `ck_leave_days` CHECK ((days > (0)::numeric))
- `ck_leave_half_one_day` CHECK ((((unit)::text = 'DAY'::text) OR (end_date = start_date)))
- `hr_leaverequest_created_by_id_7d468cfc_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `hr_leaverequest_employee_id_7b0019ae_fk_hr_employee_id` FOREIGN KEY (employee_id) REFERENCES hr_employee(id) DEFERRABLE INITIALLY DEFERRED
- `hr_leaverequest_updated_by_id_9ecd50ac_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `hr_leaverequest_doc_no_key` UNIQUE (doc_no)

인덱스:

- `hr_leaverequest_created_by_id_7d468cfc` btree (created_by_id)
- `hr_leaverequest_doc_no_943831a4_like` btree (doc_no varchar_pattern_ops)
- `hr_leaverequest_employee_id_7b0019ae` btree (employee_id)
- `hr_leaverequest_updated_by_id_9ecd50ac` btree (updated_by_id)

### hr_leaveuse

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| days | numeric(4,1) | 아니오 |  |
| grant_id | bigint | 아니오 |  |
| request_id | bigint | 아니오 |  |

제약:

- `ck_leave_use_days` CHECK ((NOT (days = (0)::numeric)))
- `hr_leaveuse_grant_id_53f20aa8_fk_hr_leavegrant_id` FOREIGN KEY (grant_id) REFERENCES hr_leavegrant(id) DEFERRABLE INITIALLY DEFERRED
- `hr_leaveuse_request_id_a4d79944_fk_hr_leaverequest_id` FOREIGN KEY (request_id) REFERENCES hr_leaverequest(id) DEFERRABLE INITIALLY DEFERRED

인덱스:

- `hr_leaveuse_grant_id_53f20aa8` btree (grant_id)
- `hr_leaveuse_request_id_a4d79944` btree (request_id)

### hr_overtimerequest

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| doc_no | character varying(20) | 아니오 |  |
| work_date | date | 아니오 |  |
| start | timestamp with time zone | 아니오 |  |
| end | timestamp with time zone | 아니오 |  |
| reason | character varying(200) | 아니오 |  |
| status | character varying(10) | 아니오 | 'DRAFT'::character varying |
| created_by_id | bigint | 예 |  |
| employee_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |

제약:

- `ck_ot_status` CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'SUBMITTED'::character varying, 'APPROVED'::character varying, 'REJECTED'::character varying, 'CANCELED'::character varying])::text[])))
- `ck_ot_time` CHECK (("end" > start))
- `hr_overtimerequest_created_by_id_5c610fa6_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `hr_overtimerequest_employee_id_ea1603d8_fk_hr_employee_id` FOREIGN KEY (employee_id) REFERENCES hr_employee(id) DEFERRABLE INITIALLY DEFERRED
- `hr_overtimerequest_updated_by_id_687de7ab_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `hr_overtimerequest_doc_no_key` UNIQUE (doc_no)

인덱스:

- `hr_overtimerequest_created_by_id_5c610fa6` btree (created_by_id)
- `hr_overtimerequest_doc_no_c0eb5c95_like` btree (doc_no varchar_pattern_ops)
- `hr_overtimerequest_employee_id_ea1603d8` btree (employee_id)
- `hr_overtimerequest_updated_by_id_687de7ab` btree (updated_by_id)

### hr_punch

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| at | timestamp with time zone | 아니오 |  |
| kind | character varying(3) | 아니오 |  |
| source | character varying(6) | 아니오 | 'DEVICE'::character varying |
| reason | character varying(100) | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| created_by_id | bigint | 예 |  |
| employee_id | bigint | 아니오 |  |

제약:

- `ck_punch_kind` CHECK (((kind)::text = ANY ((ARRAY['IN'::character varying, 'OUT'::character varying])::text[])))
- `ck_punch_manual_reason` CHECK ((((source)::text = 'DEVICE'::text) OR (((source)::text = 'MANUAL'::text) AND (NOT ((reason)::text = ''::text)))))
- `hr_punch_created_by_id_36e031d7_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `hr_punch_employee_id_5415ea05_fk_hr_employee_id` FOREIGN KEY (employee_id) REFERENCES hr_employee(id) DEFERRABLE INITIALLY DEFERRED

인덱스:

- `hr_punch_created_by_id_36e031d7` btree (created_by_id)
- `hr_punch_employee_id_5415ea05` btree (employee_id)
- `ix_punch_emp_at` btree (employee_id, at)

### hr_workschedule

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| code | character varying(20) | 아니오 |  |
| name | character varying(50) | 아니오 |  |
| start_time | time without time zone | 아니오 |  |
| end_time | time without time zone | 아니오 |  |
| break_minutes | smallint | 아니오 |  |
| workdays | character varying(7) | 아니오 |  |

제약:

- `ck_schedule_time` CHECK ((end_time > start_time))
- `ck_schedule_workdays` CHECK (((workdays)::text ~ '^[01]{7}$'::text))
- `hr_workschedule_break_minutes_check` CHECK ((break_minutes >= 0))
- `hr_workschedule_code_key` UNIQUE (code)

인덱스:

- `hr_workschedule_code_400f1b09_like` btree (code varchar_pattern_ops)

## 급여

### payroll_employeepay

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| amount | bigint | 아니오 |  |
| period | daterange | 아니오 |  |
| employee_id | bigint | 아니오 |  |
| item_id | bigint | 아니오 |  |

제약:

- `ck_employee_pay_amount` CHECK ((amount >= 0))
- `payroll_employeepay_employee_id_19349253_fk_hr_employee_id` FOREIGN KEY (employee_id) REFERENCES hr_employee(id) DEFERRABLE INITIALLY DEFERRED
- `payroll_employeepay_item_id_3a234ac5_fk_payroll_payitem_id` FOREIGN KEY (item_id) REFERENCES payroll_payitem(id) DEFERRABLE INITIALLY DEFERRED
- `ex_employee_pay_period` EXCLUDE USING gist (employee_id WITH =, item_id WITH =, period WITH &&)

인덱스:

- `payroll_employeepay_employee_id_19349253` btree (employee_id)
- `payroll_employeepay_item_id_3a234ac5` btree (item_id)

### payroll_payadjustment

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| yyyymm | character varying(6) | 아니오 |  |
| mode | character varying(3) | 아니오 |  |
| amount | bigint | 아니오 |  |
| reason | character varying(100) | 아니오 |  |
| created_by_id | bigint | 예 |  |
| employee_id | bigint | 아니오 |  |
| item_id | bigint | 아니오 |  |
| updated_by_id | bigint | 예 |  |

제약:

- `ck_pay_adjustment` CHECK ((((mode)::text = ANY ((ARRAY['SET'::character varying, 'ADD'::character varying])::text[])) AND (NOT ((reason)::text = ''::text))))
- `payroll_payadjustmen_created_by_id_ff9a7653_fk_accounts_` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `payroll_payadjustmen_updated_by_id_90652e78_fk_accounts_` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `payroll_payadjustment_employee_id_80ddd5e4_fk_hr_employee_id` FOREIGN KEY (employee_id) REFERENCES hr_employee(id) DEFERRABLE INITIALLY DEFERRED
- `payroll_payadjustment_item_id_a5cd0e3e_fk_payroll_payitem_id` FOREIGN KEY (item_id) REFERENCES payroll_payitem(id) DEFERRABLE INITIALLY DEFERRED
- `uq_pay_adjustment` UNIQUE (employee_id, yyyymm, item_id, mode)

인덱스:

- `payroll_payadjustment_created_by_id_ff9a7653` btree (created_by_id)
- `payroll_payadjustment_employee_id_80ddd5e4` btree (employee_id)
- `payroll_payadjustment_item_id_a5cd0e3e` btree (item_id)
- `payroll_payadjustment_updated_by_id_90652e78` btree (updated_by_id)

### payroll_payitem

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| code | character varying(20) | 아니오 |  |
| name | character varying(50) | 아니오 |  |
| kind | character varying(6) | 아니오 |  |
| taxable | boolean | 아니오 |  |
| ordinary | boolean | 아니오 |  |
| sort | smallint | 아니오 |  |

제약:

- `ck_pay_item_deduct_flags` CHECK ((((kind)::text = 'EARN'::text) OR ((NOT ordinary) AND (NOT taxable))))
- `ck_pay_item_kind` CHECK (((kind)::text = ANY ((ARRAY['EARN'::character varying, 'DEDUCT'::character varying, 'FIRM'::character varying])::text[])))
- `payroll_payitem_sort_check` CHECK ((sort >= 0))
- `payroll_payitem_code_key` UNIQUE (code)

인덱스:

- `payroll_payitem_code_8a1e33d2_like` btree (code varchar_pattern_ops)

### payroll_payline

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| amount | bigint | 아니오 |  |
| basis | character varying(300) | 아니오 |  |
| employee_id | bigint | 아니오 |  |
| item_id | bigint | 아니오 |  |
| run_id | bigint | 아니오 |  |

제약:

- `payroll_payline_employee_id_21b36a73_fk_hr_employee_id` FOREIGN KEY (employee_id) REFERENCES hr_employee(id) DEFERRABLE INITIALLY DEFERRED
- `payroll_payline_item_id_59b29e62_fk_payroll_payitem_id` FOREIGN KEY (item_id) REFERENCES payroll_payitem(id) DEFERRABLE INITIALLY DEFERRED
- `payroll_payline_run_id_f7fffa24_fk_payroll_payrollrun_id` FOREIGN KEY (run_id) REFERENCES payroll_payrollrun(id) DEFERRABLE INITIALLY DEFERRED
- `uq_pay_line` UNIQUE (run_id, employee_id, item_id)

인덱스:

- `payroll_payline_employee_id_21b36a73` btree (employee_id)
- `payroll_payline_item_id_59b29e62` btree (item_id)
- `payroll_payline_run_id_f7fffa24` btree (run_id)

### payroll_payout

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| amount | bigint | 아니오 |  |
| paid_date | date | 아니오 |  |
| employee_id | bigint | 아니오 |  |
| run_id | bigint | 아니오 |  |

제약:

- `ck_payout_amount` CHECK ((NOT (amount = 0)))
- `payroll_payout_employee_id_1121d43a_fk_hr_employee_id` FOREIGN KEY (employee_id) REFERENCES hr_employee(id) DEFERRABLE INITIALLY DEFERRED
- `payroll_payout_run_id_bd8471d3_fk_payroll_payrollrun_id` FOREIGN KEY (run_id) REFERENCES payroll_payrollrun(id) DEFERRABLE INITIALLY DEFERRED

인덱스:

- `payroll_payout_employee_id_1121d43a` btree (employee_id)
- `payroll_payout_run_id_bd8471d3` btree (run_id)

### payroll_payprofile

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| period | daterange | 아니오 |  |
| nps_base | bigint | 아니오 |  |
| health_base | bigint | 아니오 |  |
| emp_insured | boolean | 아니오 |  |
| family | smallint | 아니오 |  |
| children | smallint | 아니오 |  |
| tax_percent | smallint | 아니오 |  |
| employee_id | bigint | 아니오 |  |

제약:

- `ck_profile_bases` CHECK (((health_base >= 0) AND (nps_base >= 0)))
- `ck_profile_family` CHECK ((family >= 1))
- `ck_profile_tax_percent` CHECK ((tax_percent = ANY (ARRAY[80, 100, 120])))
- `payroll_payprofile_children_check` CHECK ((children >= 0))
- `payroll_payprofile_family_check` CHECK ((family >= 0))
- `payroll_payprofile_tax_percent_check` CHECK ((tax_percent >= 0))
- `payroll_payprofile_employee_id_59063604_fk_hr_employee_id` FOREIGN KEY (employee_id) REFERENCES hr_employee(id) DEFERRABLE INITIALLY DEFERRED
- `ex_pay_profile_period` EXCLUDE USING gist (employee_id WITH =, period WITH &&)

인덱스:

- `payroll_payprofile_employee_id_59063604` btree (employee_id)

### payroll_payrollrun

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| created_at | timestamp with time zone | 아니오 |  |
| updated_at | timestamp with time zone | 아니오 |  |
| yyyymm | character varying(6) | 아니오 |  |
| kind | character varying(10) | 아니오 |  |
| pay_date | date | 아니오 |  |
| status | character varying(10) | 아니오 | 'DRAFT'::character varying |
| corrects_id | bigint | 예 |  |
| created_by_id | bigint | 예 |  |
| updated_by_id | bigint | 예 |  |

제약:

- `ck_payroll_correction` CHECK ((((corrects_id IS NULL) AND ((kind)::text = 'REGULAR'::text)) OR ((corrects_id IS NOT NULL) AND ((kind)::text = 'CORRECTION'::text))))
- `payroll_payrollrun_corrects_id_55cd8553_fk_payroll_p` FOREIGN KEY (corrects_id) REFERENCES payroll_payrollrun(id) DEFERRABLE INITIALLY DEFERRED
- `payroll_payrollrun_created_by_id_cabe70b0_fk_accounts_user_id` FOREIGN KEY (created_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED
- `payroll_payrollrun_updated_by_id_1fc44105_fk_accounts_user_id` FOREIGN KEY (updated_by_id) REFERENCES accounts_user(id) DEFERRABLE INITIALLY DEFERRED

인덱스:

- `payroll_payrollrun_corrects_id_55cd8553` btree (corrects_id)
- `payroll_payrollrun_created_by_id_cabe70b0` btree (created_by_id)
- `payroll_payrollrun_updated_by_id_1fc44105` btree (updated_by_id)
- `uq_payroll_regular` btree (yyyymm) WHERE ((kind)::text = 'REGULAR'::text)

### payroll_payrule

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| key | character varying(30) | 아니오 |  |
| value | numeric(14,6) | 아니오 |  |
| period | daterange | 아니오 |  |
| source | character varying(200) | 아니오 |  |
| checked_on | date | 아니오 |  |

제약:

- `ex_pay_rule_period` EXCLUDE USING gist (key WITH =, period WITH &&)

### payroll_payslip

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| hours | jsonb | 아니오 |  |
| issued_at | timestamp with time zone | 아니오 |  |
| first_viewed_at | timestamp with time zone | 예 |  |
| employee_id | bigint | 아니오 |  |
| run_id | bigint | 아니오 |  |

제약:

- `payroll_payslip_employee_id_ebd9ca04_fk_hr_employee_id` FOREIGN KEY (employee_id) REFERENCES hr_employee(id) DEFERRABLE INITIALLY DEFERRED
- `payroll_payslip_run_id_e22e8ff6_fk_payroll_payrollrun_id` FOREIGN KEY (run_id) REFERENCES payroll_payrollrun(id) DEFERRABLE INITIALLY DEFERRED
- `uq_payslip` UNIQUE (run_id, employee_id)

인덱스:

- `payroll_payslip_employee_id_ebd9ca04` btree (employee_id)
- `payroll_payslip_run_id_e22e8ff6` btree (run_id)

### payroll_taxbracket

| 컬럼 | 자료형 | NULL | 기본값 |
|---|---|---|---|
| id | bigint | 아니오 |  |
| period | daterange | 아니오 |  |
| wage | int8range | 아니오 |  |
| family | smallint | 아니오 |  |
| tax | bigint | 아니오 |  |
| source | character varying(200) | 아니오 |  |

제약:

- `ck_tax_bracket_tax` CHECK ((tax >= 0))
- `payroll_taxbracket_family_check` CHECK ((family >= 0))
- `ex_tax_bracket` EXCLUDE USING gist (family WITH =, wage WITH &&, period WITH &&)

