# 測試清單：MCTS 雙系統決策引擎 Phase 3 套件與驗收（MCTSP3）

| 案例 ID | 測試識別 | 原始檔 |
|---|---|---|
| MCTSP3_S01_1 | test_package_schema_resources.PackageSchemaResourcesTests::test_MCTSP3_S01_1_loads_packaged_schemas_zero_warnings_and_preserves_custom_dir | tests/test_package_schema_resources.py |
| MCTSP3_S01_2 | test_package_schema_resources.PackageSchemaResourcesTests::test_MCTSP3_S01_2_loads_and_validates_in_external_cwd_subprocess | tests/test_package_schema_resources.py |
| MCTSP3_S02_1 | test_package_schema_drift.PackageSchemaDriftTests::test_MCTSP3_S02_1_packaged_and_root_schemas_zero_drift_and_detects_tampering | tests/test_package_schema_drift.py |
| MCTSP3_S03_1 | test_package_save_tree_hook.PackageSaveTreeHookTests::test_MCTSP3_S03_1_save_tree_and_save_from_tree_forward_before_write_hook_and_clean_on_error | tests/test_package_save_tree_hook.py |
| MCTSP3_S04_1 | test_package_wheel.PackageWheelTests::test_MCTSP3_S04_1_setup_cfg_and_pyproject_metadata_zero_drift | tests/test_package_wheel.py |
| MCTSP3_S04_2 | test_package_wheel.PackageWheelTests::test_MCTSP3_S04_2_offline_build_wheel_contains_schemas_and_loads_externally | tests/test_package_wheel.py |
