TIEN-DO MUSE-M1B-KENH-V2B
Baseline (goc 00c6cf5): test_m1_llm_channel 61 DAT.
Buoc 1 xong: _is_muse_provider() + _sync_client(), chat_async dung ham chung; test lai 61 DAT (se xac nhan o buoc commit).
Buoc 2 xong: _chat_muse_sync() (httpx.Client, cung body/khoa/timeout/ly do fallback nhu async), chat_sync cu thanh _chat_sync_groq(), chat_sync moi dung _is_muse_provider(); smoke sync muse OK, counts muse=1.
Buoc 3 xong: _meter_muse_ok/_meter_muse_fail (provider muse, usage tu gw hoac None, key_ref=None), goi o ca async va sync, ca thanh cong va loi; test cu van 61 DAT.
Buoc 4 xong: test_m1_llm_channel 136 DAT (61 cu + 75 moi: sync a/b/c/d/e, meter g async+sync, call_llm h).
