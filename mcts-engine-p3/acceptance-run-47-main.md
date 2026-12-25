# 完整驗收（--run）

## 結論與執行資訊

結論：通過

- 必驗案例 28 個（規格共 28 個案例，核准例外 0 個）：通過 28 個、未通過 0 個
- 指令：PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src /opt/homebrew/bin/python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern "test_*.py" tests
- 開始：2026-12-25T15:25:37.713+08:00
- 結束：2026-12-25T15:43:33.553+08:00
- 測試指令結束碼：0
- HEAD：a80013bdef076dc7705dd33a429fc8a71eb6fb5c
- 規格：docs/acceptance/mcts-engine-p3.md
- 規格雜湊：db2acad884b57984493c853d3742a669ff0d2445
- 核准紀錄版本：v2
- Python 版本：3.15.2
- 作業系統：Darwin
- ac_trace.py 路徑：/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py
- ac_trace.py 內容雜湊：2387219ccdf6e7a71a1372792325d8b18cc9857d
- ac_trace.py 所在 commit：d4d3b564e6a329065244dd87d438892330a3656e
- ac_trace.py 位於受測工作目錄之外：是
- 執行型態：事後回放
- 執行目錄：/Users/eason/playground/mcts-dual-system/.scratch/ac-runs/99e942e0

## 未通過案例

- 無

## 核准例外

- 無

## 逐案例證據表

實際資料模式只是測試自己宣告的內容，宣告與程式碼是否一致需由審查核對。

### 紅燈證據綁定

- 紅燈 commit 7dc1d95a60c1a99ae463e5458d54496bae9d7e64 不是 HEAD 的祖先；經 squash commit 1569ddd06b9e73a50bd029975ae6ed19f54d2ea9（Phase mcts-engine-p3-p3、Reviewed-SHA 4aefc42b0cd2e2509d3a75fb236ae0883260a64a）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit 7dc1d95a60c1a99ae463e5458d54496bae9d7e64 不是 HEAD 的祖先；經 squash commit 1569ddd06b9e73a50bd029975ae6ed19f54d2ea9（Phase mcts-engine-p3-p3、Reviewed-SHA 4aefc42b0cd2e2509d3a75fb236ae0883260a64a）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit d9f17e64f1e8cad9c7b206432af0744d1e6b154a 不是 HEAD 的祖先；經 squash commit 311ef868a6cba5e4082a9061e87f79674f40499c（Phase mcts-engine-p3-p4、Reviewed-SHA 64c0329c47b1213fbb3d65f8f5651fe2c1427413）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit d7e8f6774955d816c6196081a74ca2996edad135 不是 HEAD 的祖先；經 squash commit 1e938b09d689a9ef4a1b5e3687ed3d296f1e9e30（Phase mcts-engine-p3-p5、Reviewed-SHA d6e0bdd83345af3d17ae4de596940c1138e597ab）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit d7e8f6774955d816c6196081a74ca2996edad135 不是 HEAD 的祖先；經 squash commit 1e938b09d689a9ef4a1b5e3687ed3d296f1e9e30（Phase mcts-engine-p3-p5、Reviewed-SHA d6e0bdd83345af3d17ae4de596940c1138e597ab）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit d7e8f6774955d816c6196081a74ca2996edad135 不是 HEAD 的祖先；經 squash commit 1e938b09d689a9ef4a1b5e3687ed3d296f1e9e30（Phase mcts-engine-p3-p5、Reviewed-SHA d6e0bdd83345af3d17ae4de596940c1138e597ab）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit 93a6f9f2b31b1014e6a5588c9f1b22a6521e29a7 不是 HEAD 的祖先；經 squash commit f821125b6ae7b6ef9df176d29196e3981312df16（Phase mcts-engine-p3-p6、Reviewed-SHA 848d45a05fffc862e934836dd1fb0a5fc4998fee）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit f547544fd7ca04d5b5ca579c418d3a88d7839809 不是 HEAD 的祖先；經 squash commit 1cd93f8eaef0434c90ecea0abeffb7782451ceb9（Phase mcts-engine-p3-p7、Reviewed-SHA 4733c68bcd71744a9f744fd6bb6821329d486b96）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit f16234d476e59066a18db5c1b1fca9a51b2a2560 不是 HEAD 的祖先；經 squash commit db152f3346b4c91b18ad54ab961796f45e488988（Phase mcts-engine-p3-p8、Reviewed-SHA 8fe25ff07b7100fd8efca2bcd8f20603aae30fcf）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit f16234d476e59066a18db5c1b1fca9a51b2a2560 不是 HEAD 的祖先；經 squash commit db152f3346b4c91b18ad54ab961796f45e488988（Phase mcts-engine-p3-p8、Reviewed-SHA 8fe25ff07b7100fd8efca2bcd8f20603aae30fcf）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit f16234d476e59066a18db5c1b1fca9a51b2a2560 不是 HEAD 的祖先；經 squash commit db152f3346b4c91b18ad54ab961796f45e488988（Phase mcts-engine-p3-p8、Reviewed-SHA 8fe25ff07b7100fd8efca2bcd8f20603aae30fcf）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit f16234d476e59066a18db5c1b1fca9a51b2a2560 不是 HEAD 的祖先；經 squash commit db152f3346b4c91b18ad54ab961796f45e488988（Phase mcts-engine-p3-p8、Reviewed-SHA 8fe25ff07b7100fd8efca2bcd8f20603aae30fcf）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit fd9fd9921d699a4fe7be957a87247d089e563a3f 不是 HEAD 的祖先；經 squash commit 6946caa95fa9f11d7988ba0e617408248bfc7323（Phase mcts-engine-p3-p9、Reviewed-SHA ef7799df4e7f61dbfeed1e8dce4f5dd0cb32d7c3）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit fd9fd9921d699a4fe7be957a87247d089e563a3f 不是 HEAD 的祖先；經 squash commit 6946caa95fa9f11d7988ba0e617408248bfc7323（Phase mcts-engine-p3-p9、Reviewed-SHA ef7799df4e7f61dbfeed1e8dce4f5dd0cb32d7c3）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit ee2553b3199572f59aa74ff783c1a3a1ce58cff2 不是 HEAD 的祖先；經 squash commit 179f0a2e9b7b17915ff2315c44470a110710ef9a（Phase mcts-engine-p3-p10、Reviewed-SHA d6d764c398d8515fe338085a2f21e233259e5ade）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit 412f2f055be3df23f7c430251212bb0981d97a20 不是 HEAD 的祖先；經 squash commit 26c5767ea662b79874e52ecc739b2adf6771fc71（Phase mcts-engine-p3-p11、Reviewed-SHA d245995e0f6e528769212e99cf12fdb9e9f0193d）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit 412f2f055be3df23f7c430251212bb0981d97a20 不是 HEAD 的祖先；經 squash commit 26c5767ea662b79874e52ecc739b2adf6771fc71（Phase mcts-engine-p3-p11、Reviewed-SHA d245995e0f6e528769212e99cf12fdb9e9f0193d）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同

### 以 fake 通過

- MCTSP3_S01_1｜通過｜預期：5 份 Schema 均成功載入並完成合規資料驗證且執行期零棄用警告；顯式傳入自訂 `schema_dir` 與 `default_schema_dir()` 既有行為維持不變｜關鍵斷言：tests/test_package_schema_resources.py:91 # AC-ASSERT: MCTSP3_S01_1 importlib.resources exposes all 5 packaged schemas, load_schema(schema_dir=None) emits zero deprecation warnings even in isolated copy, and custom schema_dir/default_schema_dir remain compatible｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p3.md｜紅燈 commit 7dc1d95a60c1a99ae463e5458d54496bae9d7e64｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_package_schema_resources.PackageSchemaResourcesTests::test_MCTSP3_S01_1_loads_packaged_schemas_zero_warnings_and_preserves_custom_dir｜ModuleNotFoundError｜No module named 'mcts_engine.schemas'
    - 測試 test_package_schema_resources.PackageSchemaResourcesTests::test_MCTSP3_S01_1_loads_packaged_schemas_zero_warnings_and_preserves_custom_dir｜tests/test_package_schema_resources.py:76｜通過｜資料模式：fake
- MCTSP3_S01_2｜通過｜預期：儲存庫外獨立工作目錄之子程序成功載入全部 5 份隨包 Schema 並通過 `assert_valid` 驗證，子程序結束碼為 `0`｜關鍵斷言：tests/test_package_schema_resources.py:217 # AC-ASSERT: MCTSP3_S01_2 external-cwd subprocess with isolated PYTHONPATH loads all 5 packaged schemas and validates positive fixtures with exit code 0｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p3.md｜紅燈 commit 7dc1d95a60c1a99ae463e5458d54496bae9d7e64｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_package_schema_resources.PackageSchemaResourcesTests::test_MCTSP3_S01_2_loads_and_validates_in_external_cwd_subprocess｜AssertionError｜1 != 0 : external cwd subprocess failed: stdout='', stderr='Traceback (most recent call last):\n File "/Users/eason/playground/mcts-dual-system-p3/.scratch/mcts…
    - 測試 test_package_schema_resources.PackageSchemaResourcesTests::test_MCTSP3_S01_2_loads_and_validates_in_external_cwd_subprocess｜tests/test_package_schema_resources.py:169｜通過｜資料模式：fake
- MCTSP3_S02_1｜通過｜預期：兩側精確包含相同 5 份 `.schema.json` 一般實體檔案（無 symlink）且逐檔 SHA-256 完全相等；於暫存副本注入內容差異時能準確檢出漂移｜關鍵斷言：tests/test_package_schema_drift.py:110 # AC-ASSERT: MCTSP3_S02_1 packaged and root schema directories have identical 5 regular .schema.json files with matching SHA-256 digests and helper detects 1-byte tamper, missing, extra, and symlink drift｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p3.md｜紅燈 commit 7dc1d95a60c1a99ae463e5458d54496bae9d7e64｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_package_schema_drift.PackageSchemaDriftTests::test_MCTSP3_S02_1_packaged_and_root_schemas_zero_drift_and_detects_tampering｜AssertionError｜Lists differ: ['packaged schema directory does not exist: schemas'] != []
    - 測試 test_package_schema_drift.PackageSchemaDriftTests::test_MCTSP3_S02_1_packaged_and_root_schemas_zero_drift_and_detects_tampering｜tests/test_package_schema_drift.py:101｜通過｜資料模式：fake
- MCTSP3_S03_1｜通過｜預期：正常回呼於每次寫入時被觸發並成功落盤；回呼拋出例外時原樣向上傳播、目標 `tree-*.json` 不建立且私密目錄零 `.tmp` 殘留｜關鍵斷言：tests/test_package_save_tree_hook.py:172 # AC-ASSERT: MCTSP3_S03_1 save_tree and save_from_tree invoke before_write_hook once on success, persist trajectory-schema-valid files, and propagate hook RuntimeError without target or .tmp remnants｜紅燈證據：既有案例，免填｜規格資料計畫：fake｜實際資料模式：fake
    - 測試 test_package_save_tree_hook.PackageSaveTreeHookTests::test_MCTSP3_S03_1_save_tree_and_save_from_tree_forward_before_write_hook_and_clean_on_error｜tests/test_package_save_tree_hook.py:139｜通過｜資料模式：fake
- MCTSP3_S04_1｜通過｜預期：兩份封裝設定解析後之名稱、版本、Python 版本門檻與 `mcts_engine.schemas` 封裝規則完全一致，且 `dependencies`／`install_requires` 均為空｜關鍵斷言：tests/test_package_wheel.py:442 # AC-ASSERT: MCTSP3_S04_1 setup.cfg and pyproject.toml both exist as non-symlinks with identical metadata, empty dependencies, src package discovery, and mcts_engine.schemas package-data rules, and drift probes fail｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p4.md｜紅燈 commit d9f17e64f1e8cad9c7b206432af0744d1e6b154a｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_package_wheel.PackageWheelTests::test_MCTSP3_S04_1_setup_cfg_and_pyproject_metadata_zero_drift｜AssertionError｜Lists differ: ['setup.cfg is missing'] != []
    - 測試 test_package_wheel.PackageWheelTests::test_MCTSP3_S04_1_setup_cfg_and_pyproject_metadata_zero_drift｜tests/test_package_wheel.py:433｜通過｜資料模式：fake
- MCTSP3_S04_2｜通過｜預期：建出之 `.whl` 含 `mcts_engine/schemas/__init__.py` 與全部 5 份 `.schema.json`；外部子程序確認 `mcts_engine.__file__` 位於解壓目錄下並成功載入驗證全部 5 份 Schema｜關鍵斷言：tests/test_package_wheel.py:533 # AC-ASSERT: MCTSP3_S04_2 offline build_wheel builds mcts_engine-0.1.0 wheel with zero Requires-Dist and all 5 exact-SHA schemas, and external unpacked import loads and validates all 5 schemas｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p4.md｜紅燈 commit d9f17e64f1e8cad9c7b206432af0744d1e6b154a｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_package_wheel.PackageWheelTests::test_MCTSP3_S04_2_offline_build_wheel_contains_schemas_and_loads_externally｜AssertionError｜'mcts_engine/schemas/system1-request.schema.json' not found in {'mcts_engine/generators.py', 'mcts_engine/trajectory.py', 'mcts_engine/heuristics.py', 'mcts_eng…
    - 測試 test_package_wheel.PackageWheelTests::test_MCTSP3_S04_2_offline_build_wheel_contains_schemas_and_loads_externally｜tests/test_package_wheel.py:494｜通過｜資料模式：fake
- MCTSP3_S05_1｜通過｜預期：請求載荷含指定 `model`、高溫 `temperature` 與 `messages`，回應經 `validate_candidate_sequence` 驗證回傳不可變 `Candidate` 序列，且 `LocalChatServer.stop()` 後零殘留執行緒｜關鍵斷言：tests/test_system2_policy.py:112 # AC-ASSERT: MCTSP3_S05_1 PolicyGenerator sends model, high temperature, and snapshot text to 127.0.0.1 /v1/chat/completions and returns immutable Candidate tuple｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p5.md｜紅燈 commit d7e8f6774955d816c6196081a74ca2996edad135｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_system2_policy.System2PolicyTests::test_MCTSP3_S05_1_policy_generator_http_roundtrip_and_zero_stray_threads｜AssertionError｜Tuples differ: (Candidate(action_id='__stub__', description='', probability=None),) != (Candidate(action_id='act_alpha', description='Verify schema fi[99 chars]…
    - 測試 test_system2_policy.System2PolicyTests::test_MCTSP3_S05_1_policy_generator_http_roundtrip_and_zero_stray_threads｜tests/test_system2_policy.py:39｜通過｜資料模式：fake
- MCTSP3_S05_2｜通過｜預期：非本機明文 HTTP 或未顯式允許遠端時於連線前拒絕；收到 3xx 重導向、5xx 狀態碼或非有限數 JSON 時嚴格拋出 `ContractViolation`｜關鍵斷言：tests/test_system2_policy.py:182 # AC-ASSERT: MCTSP3_S05_2 HttpChatGateway rejects remote URLs without allow_remote=True, non-HTTPS remote URLs, 3xx redirects, HTTP 5xx, and NaN/Infinity JSON｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p5.md｜紅燈 commit d7e8f6774955d816c6196081a74ca2996edad135｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_system2_policy.System2PolicyTests::test_MCTSP3_S05_2_gateway_rejects_unsafe_urls_redirects_5xx_and_nonfinite_json｜AssertionError｜ContractViolation not raised
    - 測試 test_system2_policy.System2PolicyTests::test_MCTSP3_S05_2_gateway_rejects_unsafe_urls_redirects_5xx_and_nonfinite_json｜tests/test_system2_policy.py:171｜通過｜資料模式：fake
- MCTSP3_S06_1｜通過｜預期：本地伺服器精確收到 2 次請求，呼叫端成功回傳第 2 次回應解析出之合規 `Candidate` 序列｜關鍵斷言：tests/test_system2_retry.py:133 # AC-ASSERT: MCTSP3_S06_1 PolicyGenerator retries malformed content once within max_retries=1, server receives 2 requests, and valid Candidate tuple is returned｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p5.md｜紅燈 commit d7e8f6774955d816c6196081a74ca2996edad135｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_system2_retry.System2RetryTests::test_MCTSP3_S06_1_recovers_when_second_attempt_within_max_retries_is_valid｜AssertionError｜0 != 2
    - 測試 test_system2_retry.System2RetryTests::test_MCTSP3_S06_1_recovers_when_second_attempt_within_max_retries_is_valid｜tests/test_system2_retry.py:98｜通過｜資料模式：fake
- MCTSP3_S06_2｜通過｜預期：總請求次數不超過 `1 + max_retries` 且所有嘗試共用單一截止時限（每次扣除已耗時），超限或時限耗盡立即拋出 `ContractViolation`，絕不回傳部分結果｜關鍵斷言：tests/test_system2_retry.py:206 # AC-ASSERT: MCTSP3_S06_2 Consecutive malformed responses stop at 1 + max_retries requests and shared deadline depletion aborts retry fail-closed with ContractViolation｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p5.md｜紅燈 commit d7e8f6774955d816c6196081a74ca2996edad135｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_system2_retry.System2RetryTests::test_MCTSP3_S06_2_fails_closed_on_retry_exhaustion_or_shared_deadline_depletion｜AssertionError｜ContractViolation not raised
    - 測試 test_system2_retry.System2RetryTests::test_MCTSP3_S06_2_fails_closed_on_retry_exhaustion_or_shared_deadline_depletion｜tests/test_system2_retry.py:179｜通過｜資料模式：fake
- MCTSP3_S07_1｜通過｜預期：合規回應時請求具低溫設定並回傳非空字串；當 `choices[0].message.content` 為空字串、純空白或缺漏欄位時拋出 `ContractViolation`｜關鍵斷言：tests/test_system2_executor.py:77 # AC-ASSERT: MCTSP3_S07_1 FinalExecutor sends low temperature and golden trajectory context, returns non-empty string, and raises ContractViolation on blank or malformed responses｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p5.md｜紅燈 commit d7e8f6774955d816c6196081a74ca2996edad135｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_system2_executor.System2ExecutorTests::test_MCTSP3_S07_1_final_executor_returns_answer_at_low_temp_and_rejects_blank_or_malformed｜AssertionError｜'__stub__' != 'Final verified deployment decision.'
    - 測試 test_system2_executor.System2ExecutorTests::test_MCTSP3_S07_1_final_executor_returns_answer_at_low_temp_and_rejects_blank_or_malformed｜tests/test_system2_executor.py:36｜通過｜資料模式：fake
- MCTSP3_S07_2｜通過｜預期：環境變數注入時請求標頭正確攜帶憑證；遠端 HTTPS 目標缺環境變數時拋出 `ContractViolation`；閘道器 `repr()` 與所有失敗例外訊息均不含執行期注入之假憑證內容｜關鍵斷言：tests/test_system2_executor.py:188 # AC-ASSERT: MCTSP3_S07_2 Authorization header carries env credential without storing on gateway, remote fails closed when env missing, and repr/exceptions never leak credential｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p5.md｜紅燈 commit d7e8f6774955d816c6196081a74ca2996edad135｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_system2_executor.System2ExecutorTests::test_MCTSP3_S07_2_env_only_credentials_fail_closed_when_missing_and_never_leak｜AssertionError｜ContractViolation not raised
    - 測試 test_system2_executor.System2ExecutorTests::test_MCTSP3_S07_2_env_only_credentials_fail_closed_when_missing_and_never_leak｜tests/test_system2_executor.py:132｜通過｜資料模式：fake
- MCTSP3_S08_1｜通過｜預期：呼叫前已耗盡時不呼叫生成器並以 `latency_budget_exhausted` 收斂；支援 `timeout` 時傳入 `max(0.0, run_deadline - clock())` 實際限制 `HttpChatGateway` 等待時間；返回後超限亦以 `latency_budget_exhausted` 收斂；無 `timeout` 參數之傳統替身完全相容｜關鍵斷言：tests/test_system2_deadline.py:460 # AC-ASSERT: MCTSP3_S08_1 DecisionEngine passes remaining run_deadline to timeout-capable PolicyGenerator, stops on pre/post overrun, and stays compatible with legacy doubles｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p6.md｜紅燈 commit 93a6f9f2b31b1014e6a5588c9f1b22a6521e29a7｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_system2_deadline.System2DeadlineTests::test_MCTSP3_S08_1_engine_deducts_policy_deadline_converges_on_overrun_and_keeps_legacy_compat｜AssertionError｜1 != 0
    - 測試 test_system2_deadline.System2DeadlineTests::test_MCTSP3_S08_1_engine_deducts_policy_deadline_converges_on_overrun_and_keeps_legacy_compat｜tests/test_system2_deadline.py:423｜通過｜資料模式：fake
- MCTSP3_S08_2｜通過｜預期：呼叫前預算耗盡時不發送 `FinalExecutor` 請求；執行逾時或返回後超過 `run_deadline` 時依契約收斂或拋出 `ContractViolation`，不放行超限結果｜關鍵斷言：tests/test_system2_deadline.py:553 # AC-ASSERT: MCTSP3_S08_2 DecisionEngine blocks FinalExecutor dispatch at 0 requests when budget is exhausted, deducts timeout during execution, and rejects post-call overruns｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p6.md｜紅燈 commit 93a6f9f2b31b1014e6a5588c9f1b22a6521e29a7｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_system2_deadline.System2DeadlineTests::test_MCTSP3_S08_2_engine_enforces_run_deadline_before_during_and_after_final_executor｜AssertionError｜ContractViolation not raised
    - 測試 test_system2_deadline.System2DeadlineTests::test_MCTSP3_S08_2_engine_enforces_run_deadline_before_during_and_after_final_executor｜tests/test_system2_deadline.py:468｜通過｜資料模式：fake
- MCTSP3_S09_1｜通過｜預期：成功於私密目錄原子寫入 `.jsonl` 位元組；`before_open_hook`、`before_write_hook`、`before_replace_hook`、`before_commit_hook` 依序觸發，任一回呼拋錯時目標檔不被破壞且零 `.tmp` 殘留｜關鍵斷言：tests/test_distill_overlay_write.py:93 # AC-ASSERT: MCTSP3_S09_1 atomic_write_private_bytes atomically writes UTF-8 JSONL bytes and matches read-back bytes｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p7.md｜紅燈 commit f547544fd7ca04d5b5ca579c418d3a88d7839809｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_distill_overlay_write.DistillOverlayWriteTests::test_MCTSP3_S09_1_atomic_write_private_bytes_shares_hooks_fallback_and_cleans_on_error｜AssertionError｜Posix[51 chars]scratch/p3_s09_h7roehgw/private_store/stub.jsonl') != Posix[51 chars]scratch/p3_s09_h7roehgw/private_store/exports/dpo/train.jsonl')
    - 測試 test_distill_overlay_write.DistillOverlayWriteTests::test_MCTSP3_S09_1_atomic_write_private_bytes_shares_hooks_fallback_and_cleans_on_error｜tests/test_distill_overlay_write.py:69｜通過｜資料模式：fake
- MCTSP3_S09_2｜通過｜預期：均嚴格 `fail-closed` 拋出 `ForcedPublicMode`、`PrivateDirUnavailable` 或契約安全例外，不建立任何目標檔且公開追蹤目錄零寫入｜關鍵斷言：tests/test_distill_overlay_write.py:295 # AC-ASSERT: MCTSP3_S09_2 non-bytes payloads and non-callable hooks fail closed with ContractViolation｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p7.md｜紅燈 commit f547544fd7ca04d5b5ca579c418d3a88d7839809｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_distill_overlay_write.DistillOverlayWriteTests::test_MCTSP3_S09_2_atomic_write_private_bytes_fails_closed_on_traversal_symlink_and_public_modes｜AssertionError｜ContractViolation not raised
    - 測試 test_distill_overlay_write.DistillOverlayWriteTests::test_MCTSP3_S09_2_atomic_write_private_bytes_fails_closed_on_traversal_symlink_and_public_modes｜tests/test_distill_overlay_write.py:267｜通過｜資料模式：fake
- MCTSP3_S10_1｜通過｜預期：每棵合規樹匯出 `golden_trajectory` 與保留分支序列；缺搜尋樹狀態脈絡時每筆紀錄含 `"record_level": "id_only"` 與 `"has_state_context": false`；同輸入重跑兩次位元組完全一致；不合 Schema 之軌跡拋出 `ContractViolation`｜關鍵斷言：tests/test_distill_expert.py:188 # AC-ASSERT: MCTSP3_S10_1 expert export writes train/val JSONL with golden_trajectory, chosen, and id_only markers when search_trees are omitted｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p8.md｜紅燈 commit f16234d476e59066a18db5c1b1fca9a51b2a2560｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_distill_expert.DistillExpertTests::test_MCTSP3_S10_1_exports_expert_iteration_with_schema_validation_id_only_and_determinism｜AssertionError｜'expert_train' not found in {}
    - 測試 test_distill_expert.DistillExpertTests::test_MCTSP3_S10_1_exports_expert_iteration_with_schema_validation_id_only_and_determinism｜tests/test_distill_expert.py:109｜通過｜資料模式：fake
- MCTSP3_S11_1｜通過｜預期：差距嚴格大於 `min_margin` 者輸出配對，差距恰好等於或小於 `min_margin` 與跨父節點組合均被排除；無搜尋樹脈絡時標記 `"record_level": "id_only"` 與 `"has_state_context": false`；`min_margin < 0` 時拋出 `ContractViolation`｜關鍵斷言：tests/test_distill_dpo.py:146 # AC-ASSERT: MCTSP3_S11_1 only same-parent pairs with chosen.value - rejected.value > min_margin are retained (0.8 - 0.6 == 0.2, < 0.2, and cross-parent excluded)｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p8.md｜紅燈 commit f16234d476e59066a18db5c1b1fca9a51b2a2560｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_distill_dpo.DistillDpoTests::test_MCTSP3_S11_1_pairs_same_parent_strictly_above_min_margin_and_rejects_negative｜AssertionError｜'dpo_train' not found in {}
    - 測試 test_distill_dpo.DistillDpoTests::test_MCTSP3_S11_1_pairs_same_parent_strictly_above_min_margin_and_rejects_negative｜tests/test_distill_dpo.py:100｜通過｜資料模式：fake
- MCTSP3_S12_1｜通過｜預期：同一 `task_id` 下所有 `tree_id` 全數落入同一 `train` 或 `val` 檔案，且匯出之 `train` 與 `val` 在 `task_id` 集合及 `tree_id` 集合之交集均為空｜關鍵斷言：tests/test_distill_split.py:169 # AC-ASSERT: MCTSP3_S12_1 all trees for a task land in the same split and train/val task_id and tree_id intersections are empty｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p8.md｜紅燈 commit f16234d476e59066a18db5c1b1fca9a51b2a2560｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_distill_split.DistillSplitTests::test_MCTSP3_S12_1_splits_by_normalized_task_hash_with_zero_task_or_tree_leakage｜AssertionError｜'expert_train' not found in {}
    - 測試 test_distill_split.DistillSplitTests::test_MCTSP3_S12_1_splits_by_normalized_task_hash_with_zero_task_or_tree_leakage｜tests/test_distill_split.py:98｜通過｜資料模式：fake
- MCTSP3_S12_2｜通過｜預期：立即拋出 `ContractViolation` 並中止匯出，私密目錄不寫入任何殘缺或未驗證切分之資料集檔案｜關鍵斷言：tests/test_distill_split.py:211 # AC-ASSERT: MCTSP3_S12_2 missing tree_id, blank task_id, and contradictory mappings raise ContractViolation and leave zero output files｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p8.md｜紅燈 commit f16234d476e59066a18db5c1b1fca9a51b2a2560｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_distill_split.DistillSplitTests::test_MCTSP3_S12_2_fails_closed_on_missing_blank_or_contradictory_task_map｜AssertionError｜ContractViolation not raised
    - 測試 test_distill_split.DistillSplitTests::test_MCTSP3_S12_2_fails_closed_on_missing_blank_or_contradictory_task_map｜tests/test_distill_split.py:190｜通過｜資料模式：fake
- MCTSP3_S13_1｜通過｜預期：私密模式下輸出檔僅存在於私密目錄內，儲存庫公開追蹤目錄與 `public_sample/` 無任何 `.jsonl` 寫入；公開模式或目錄不可用時拋出 `ForcedPublicMode` 或 `PrivateDirUnavailable` 且零檔案落盤｜關鍵斷言：tests/test_distill_private_write.py:125 # AC-ASSERT: MCTSP3_S13_1 compliant private mode writes Expert and DPO JSONL solely inside private_dir with zero writes to public repo or public_sample｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p8.md｜紅燈 commit f16234d476e59066a18db5c1b1fca9a51b2a2560｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_distill_private_write.DistillPrivateWriteTests::test_MCTSP3_S13_1_writes_datasets_only_to_private_dir_and_fails_closed_on_public_or_missing｜AssertionError｜'expert_train' not found in {}
    - 測試 test_distill_private_write.DistillPrivateWriteTests::test_MCTSP3_S13_1_writes_datasets_only_to_private_dir_and_fails_closed_on_public_or_missing｜tests/test_distill_private_write.py:86｜通過｜資料模式：fake
- MCTSP3_S14_1｜通過｜預期：L1 節點通過檢查；L0、L2（`WF-09`）與未知節點均拋出 `ContractViolation`，且顯式使用傳入之 `repo_root` 而不誤判本儲存庫根目錄｜關鍵斷言：tests/test_p3_kevh_bridge.py:226 # AC-ASSERT: MCTSP3_S14_1 KevhRedlineGuard passes L1 node with explicit repo_root and translates L0, L2 WF-09, unknown, and blank nodes to ContractViolation｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p9.md｜紅燈 commit fd9fd9921d699a4fe7be957a87247d089e563a3f｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_p3_kevh_bridge.KevhBridgeTests::test_MCTSP3_S14_1_guard_loads_kevh_redline_with_explicit_repo_root_and_maps_violations｜AssertionError｜ContractViolation not raised
    - 測試 test_p3_kevh_bridge.KevhBridgeTests::test_MCTSP3_S14_1_guard_loads_kevh_redline_with_explicit_repo_root_and_maps_violations｜tests/test_p3_kevh_bridge.py:181｜通過｜資料模式：fake
- MCTSP3_S14_2｜通過｜預期：頂層 `ModuleNotFoundError` 為缺少 `kevh` 時依組態進入離線未啟用模式（必備模式下拋出 `ContractViolation`）；當假 `kevh` 套件內部拋出 `ImportError` 時無論組態均拋出 `ContractViolation`｜關鍵斷言：tests/test_p3_kevh_bridge.py:271 # AC-ASSERT: MCTSP3_S14_2 missing top-level kevh honors allow_unavailable while any broken internal kevh import fails closed with ContractViolation｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p9.md｜紅燈 commit fd9fd9921d699a4fe7be957a87247d089e563a3f｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_p3_kevh_bridge.KevhBridgeTests::test_MCTSP3_S14_2_distinguishes_missing_top_level_kevh_from_broken_internal_imports｜AssertionError｜ContractViolation not raised
    - 測試 test_p3_kevh_bridge.KevhBridgeTests::test_MCTSP3_S14_2_distinguishes_missing_top_level_kevh_from_broken_internal_imports｜tests/test_p3_kevh_bridge.py:257｜通過｜資料模式：fake
- MCTSP3_S15_1｜通過｜預期：非 L1 節點於進入 `DecisionEngine.run` 前拋出 `ContractViolation`，快思考評估器、Shadow 評估器與本地 `LocalChatServer` 收到之請求數均為 `0`；L1 節點正常執行並回傳決策結果｜關鍵斷言：tests/test_p3_kevh_integration.py:331 # AC-ASSERT: MCTSP3_S15_1 non-L1 nodes raise ContractViolation before DecisionEngine.run with 0 System 1, Shadow, and LocalChatServer calls while L1 runs normally｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p9.md｜紅燈 commit fd9fd9921d699a4fe7be957a87247d089e563a3f｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_p3_kevh_integration.KevhIntegrationTests::test_MCTSP3_S15_1_redline_guard_blocks_non_l1_with_zero_downstream_calls｜AssertionError｜ContractViolation not raised
    - 測試 test_p3_kevh_integration.KevhIntegrationTests::test_MCTSP3_S15_1_redline_guard_blocks_non_l1_with_zero_downstream_calls｜tests/test_p3_kevh_integration.py:273｜通過｜資料模式：fake
- MCTSP3_S16_1｜通過｜預期：報告含樣本數、ECE、門檻（`<= 0.05`）、建議、`human_approved` 與四項 Shadow 安全旗標並經 `overlay` 寫入私密目錄；僅 `ECE <= 0.05` 且 `human_approved=True` 時建議可晉升，未核准或 `ECE > 0.05` 皆不晉升，重跑輸出具決定性｜關鍵斷言：tests/test_p3_calibration.py:208 # AC-ASSERT: MCTSP3_S16_1 CalibrationReport computes exact ECE, enforces human_approved=True and ece_max<=0.05, locks four Shadow safety flags, and writes deterministic private report｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p10.md｜紅燈 commit ee2553b3199572f59aa74ff783c1a3a1ce58cff2｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_p3_calibration.CalibrationTests::test_MCTSP3_S16_1_evaluates_ece_enforces_human_gate_and_writes_deterministic_private_report｜AssertionError｜0 != 1
    - 測試 test_p3_calibration.CalibrationTests::test_MCTSP3_S16_1_evaluates_ece_enforces_human_gate_and_writes_deterministic_private_report｜tests/test_p3_calibration.py:172｜通過｜資料模式：fake
- MCTSP3_S16_2｜通過｜預期：一律拋出 `ContractViolation` 並拒絕落盤，絕不由預測機率推導真值標籤｜關鍵斷言：tests/test_p3_calibration.py:446 # AC-ASSERT: MCTSP3_S16_2 Calibration rejects missing truth labels, duplicate IDs, non-binary labels, out-of-range/non-finite probabilities, empty sets, duplicate keys, and symlinks with ContractViolation and zero private writes｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p10.md｜紅燈 commit ee2553b3199572f59aa74ff783c1a3a1ce58cff2｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_p3_calibration.CalibrationTests::test_MCTSP3_S16_2_fails_closed_on_missing_labels_duplicate_ids_and_invalid_inputs｜AssertionError｜ContractViolation not raised
    - 測試 test_p3_calibration.CalibrationTests::test_MCTSP3_S16_2_fails_closed_on_missing_labels_duplicate_ids_and_invalid_inputs｜tests/test_p3_calibration.py:428｜通過｜資料模式：fake
- MCTSP3_S17_1｜通過｜預期：合規參數執行以結束碼 `0` 完成；無效參數用法以結束碼 `2` 結束；觸發公開模式拒寫、L2 `WF-09` 紅線攔截或 System 2 逾時時以非 `0` 結束且 `stdout`／`stderr` 不含環境變數假憑證字樣｜關鍵斷言：tests/test_p3_cli.py:288 # AC-ASSERT: MCTSP3_S17_1 run/export/calibrate exit 0, usage errors exit 2, public mode/L2 WF-09/System 2 timeout exit non-0 with zero credential leakage｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p11.md｜紅燈 commit 412f2f055be3df23f7c430251212bb0981d97a20｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_p3_cli.CliTests::test_MCTSP3_S17_1_cli_subcommands_exit_codes_and_credential_redaction｜AssertionError｜99 != 0 : run failed: stdout='', stderr=''
    - 測試 test_p3_cli.CliTests::test_MCTSP3_S17_1_cli_subcommands_exit_codes_and_credential_redaction｜tests/test_p3_cli.py:217｜通過｜資料模式：fake
- MCTSP3_S18_1｜通過｜預期：三步驟子程序皆以結束碼 `0` 完成，私密目錄內軌跡、雙格式 `train`／`val` JSONL 與校準報告均符合結構與零洩漏契約，且儲存庫公開追蹤目錄保持完全乾淨｜關鍵斷言：tests/test_p3_e2e.py:247 # AC-ASSERT: MCTSP3_S18_1 three-step CLI workflow (run -> export -> calibrate) exits 0, validates schemas and zero train/val leakage, and leaves public tree untouched｜紅燈證據：../mcts-dual-system-records/mcts-engine-p3/red-p11.md｜紅燈 commit 412f2f055be3df23f7c430251212bb0981d97a20｜規格雜湊 db2acad884b57984493c853d3742a669ff0d2445｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_p3_e2e.EndToEndTests::test_MCTSP3_S18_1_cli_pipeline_run_export_calibrate_zero_leakage｜AssertionError｜99 != 0 : run tree-e2e-1 failed: stdout='', stderr=''
    - 測試 test_p3_e2e.EndToEndTests::test_MCTSP3_S18_1_cli_pipeline_run_export_calibrate_zero_leakage｜tests/test_p3_e2e.py:148｜通過｜資料模式：fake

### 以 sandbox／real 通過

- 無

### 未通過或核准例外（不計入通過）

- 無

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
