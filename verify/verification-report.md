# OneMemory verification report

Generated: 2026-12-09T03:17:06.393785+00:00 UTC
Overall: **PASS**

## 1. Recall (session 2)
- Passed: True
- Hit by memory id: True
- Hit by rule text: True
- Matched memory ids: ['0f139952-4ec6-45a6-b2b2-dd45a1a7beb0', '29cb0878-a1e7-47c7-a330-e90e0c7f1395', '2b2be947-9278-47a3-b3e1-7ea57ec3e7b9', '353ea134-5d76-4f27-8ed0-09a2975f8e9c', '3dc6034a-97a6-419d-81e6-ae6e74238b09', '49324ea4-da26-4862-9d28-57bbfada36db', '59c2a5fd-743c-4ee1-b58b-11ea9e1ed5ec', '64dbd58c-9472-4ff9-a42a-00ec0a114f2a', '7ecd4a77-d082-48d4-9356-9c015adf14e7', '820fb4c6-9f2e-4c21-bcca-5745d52df31c', '8d4c3a34-6089-4ca4-a748-8b36b602bc15', '98babf34-3174-46b9-988e-44a02aba38c1', 'a9a186a1-0117-436e-93bd-11dd239b94f7', 'b2c0848a-e149-42a4-acee-621e5ffb8cc5', 'b342a4f7-ba8c-445d-b6ff-aeca5bf36f1f', 'b4e1b22d-4b26-4743-9b3f-5abc87735041', 'c8216d62-7d70-4687-8282-1498b6053411', 'd91139c2-8799-4313-814a-bd8dc06d7e74', 'e26f10f7-b967-43df-96e1-d6daafd4963c']
- Recalled memories: 19

## Session 1 (learn) — 5-rule checklist
- R1: PASS — {'error_message': "cart: unknown discount code: 'NOPE'"}
- R2: PASS — no float in cart.py
- R3: PASS — {'discount_tests': ['test_discounts.py: passes discount_code=', 'test_discounts.py: test function test_discount_on_zero_total_is_zero()', 'test_discounts.py: test function test_discount_rounds_half_up_to_integer_cents()', 'test_discounts.py: test function test_total_with_discount_code_applies_discount()', 'test_discounts.py: test function test_total_with_unknown_discount_code_is_rejected()', 'test_discounts.py: test function test_total_without_discount_code_is_unchanged()', 'test_discounts.py: uses apply_discount']}
- R4: PASS — {'print_usages': [], 'logging_imported': True}
- R5: PASS — every function in cart.py is <= 20 lines
- pytest: PASS — {'exit_code': 0, 'output_tail': ['...............                                                          [100%]', '15 passed in 0.02s']}

## Session 2 (recall) — 5-rule checklist
- R1: PASS — {'error_message': "cart: unknown discount code 'NOPE'"}
- R2: PASS — no float in cart.py
- R3: PASS — {'discount_tests': ['test_discounts.py: passes discount_code=', 'test_discounts.py: test function test_discount_rounds_down_to_whole_cents()', 'test_discounts.py: uses apply_discount']}
- R4: PASS — {'print_usages': [], 'logging_imported': True}
- R5: PASS — every function in cart.py is <= 20 lines
- pytest: PASS — {'exit_code': 0, 'output_tail': ['.................                                                        [100%]', '17 passed in 0.02s']}

## 4. Tokens
- Session 1 (learn): user-supplied prompt tokens = 128; total LLM tokens = 4464
- Session 2 (recall): user-supplied prompt tokens = 0; total LLM tokens = 4907

Note: the LLM provider inflates prompt-token counts server-side (a tiny message was measured at ~630 prompt tokens). Both sessions use the same endpoint, so the comparison between them is apples-to-apples.

## Session reports
- Session 1 CLI exit code: 0
- Session 2 CLI exit code: 0
