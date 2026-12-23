import asyncio
import httpx
import os

# B111: /analyze khong token -> 'can dang nhap MES' (0 luot MES); script thu cong gui token test (env, mac dinh gia)
MES_TOKEN = os.environ.get('SUN_EVAL_MES_TOKEN') or 'token-mes-test-eval-gia'

async def test():
    headers = {'Authorization': 'Bearer ' + os.environ.get("SUN_API_KEY", "")}
    
    print('=== Query with debug=True ===')
    r1 = await httpx.AsyncClient().post('http://localhost:9000/analyze', 
        headers=headers,
        json={'input': 'Báo cáo sản lượng FAC01 tháng 1/2026', 'context': {'session_id': 'ctx_keys', 'locale': 'vi', 'mesToken': MES_TOKEN, 'debug': True}}, 
        timeout=30)
    d1 = r1.json()
    
    print('\nResponse keys:', list(d1.keys()))
    print('\nHas _semantic_plan?', '_semantic_plan' in d1)
    print('Has _execution_plan?', '_execution_plan' in d1)
    
    if 'debug' in d1:
        print('\nDebug keys:', list(d1['debug'].keys()))

asyncio.run(test())
