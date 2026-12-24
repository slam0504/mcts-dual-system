# 測試清單：MCTS 雙系統決策引擎 Phase 3 套件與驗收（MCTSP3）

| 案例 ID | 測試識別 | 原始檔 |
|---|---|---|
| MCTSP3_S01_1 | test_package_schema_resources.PackageSchemaResourcesTests::test_MCTSP3_S01_1_loads_packaged_schemas_zero_warnings_and_preserves_custom_dir | tests/test_package_schema_resources.py |
| MCTSP3_S01_2 | test_package_schema_resources.PackageSchemaResourcesTests::test_MCTSP3_S01_2_loads_and_validates_in_external_cwd_subprocess | tests/test_package_schema_resources.py |
| MCTSP3_S02_1 | test_package_schema_drift.PackageSchemaDriftTests::test_MCTSP3_S02_1_packaged_and_root_schemas_zero_drift_and_detects_tampering | tests/test_package_schema_drift.py |
| MCTSP3_S03_1 | test_package_save_tree_hook.PackageSaveTreeHookTests::test_MCTSP3_S03_1_save_tree_and_save_from_tree_forward_before_write_hook_and_clean_on_error | tests/test_package_save_tree_hook.py |
| MCTSP3_S04_1 | test_package_wheel.PackageWheelTests::test_MCTSP3_S04_1_setup_cfg_and_pyproject_metadata_zero_drift | tests/test_package_wheel.py |
| MCTSP3_S04_2 | test_package_wheel.PackageWheelTests::test_MCTSP3_S04_2_offline_build_wheel_contains_schemas_and_loads_externally | tests/test_package_wheel.py |
| MCTSP3_S05_1 | test_system2_policy.System2PolicyTests::test_MCTSP3_S05_1_policy_generator_http_roundtrip_and_zero_stray_threads | tests/test_system2_policy.py |
| MCTSP3_S05_2 | test_system2_policy.System2PolicyTests::test_MCTSP3_S05_2_gateway_rejects_unsafe_urls_redirects_5xx_and_nonfinite_json | tests/test_system2_policy.py |
| MCTSP3_S06_1 | test_system2_retry.System2RetryTests::test_MCTSP3_S06_1_recovers_when_second_attempt_within_max_retries_is_valid | tests/test_system2_retry.py |
| MCTSP3_S06_2 | test_system2_retry.System2RetryTests::test_MCTSP3_S06_2_fails_closed_on_retry_exhaustion_or_shared_deadline_depletion | tests/test_system2_retry.py |
| MCTSP3_S07_1 | test_system2_executor.System2ExecutorTests::test_MCTSP3_S07_1_final_executor_returns_answer_at_low_temp_and_rejects_blank_or_malformed | tests/test_system2_executor.py |
| MCTSP3_S07_2 | test_system2_executor.System2ExecutorTests::test_MCTSP3_S07_2_env_only_credentials_fail_closed_when_missing_and_never_leak | tests/test_system2_executor.py |
| MCTSP3_S08_1 | test_system2_deadline.System2DeadlineTests::test_MCTSP3_S08_1_engine_deducts_policy_deadline_converges_on_overrun_and_keeps_legacy_compat | tests/test_system2_deadline.py |
| MCTSP3_S08_2 | test_system2_deadline.System2DeadlineTests::test_MCTSP3_S08_2_engine_enforces_run_deadline_before_during_and_after_final_executor | tests/test_system2_deadline.py |
