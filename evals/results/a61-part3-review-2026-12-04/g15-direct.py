import os,time,faulthandler
faulthandler.dump_traceback_later(18)
print("IMPORT",flush=True)
from backend.tests.test_repeat_write_approval import test_va13_an_imported_draft_with_a_cycle_after_the_repeat_terminates as test
print("START va13",flush=True)
start=time.monotonic()
try:
 test()
except AssertionError as exc:
 print("PLANNED_ASSERTION_FAILED",str(exc),"seconds",time.monotonic()-start,flush=True);os._exit(1)
print("PASSED",time.monotonic()-start,flush=True);os._exit(0)
