# Project standard

These rules apply to every change made in this project. They are the
standard the demo agent learns in session 1 and recalls from Meko in
session 2.

1. Errors: every new public function validates its inputs and raises ValueError with a message starting 'cart: '.
2. Money: amounts are integer cents only, never float.
3. Tests: every new behavior gets a test in tests/.
4. Logging: no print() in library code; use logging.
5. Size: functions stay under 20 lines; split helpers when longer.
