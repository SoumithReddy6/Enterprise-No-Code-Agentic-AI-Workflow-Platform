xxxxxxx................................................................. [  3%]
........................................................................ [  6%]
........................................................................ [  9%]
........................................................................ [ 12%]
........................................................................ [ 15%]
........................................................................ [ 18%]
........................................................................ [ 22%]
........................................................................ [ 25%]
........................................................................ [ 28%]
........................................................................ [ 31%]
........................................................................ [ 34%]
........................................................................ [ 37%]
........................................................................ [ 40%]
........................................................................ [ 44%]
......................................s.s...s........................... [ 47%]
........................................................................ [ 50%]
........................................................................ [ 53%]
........................................................................ [ 56%]
...............................................................F........ [ 59%]
........................................................................ [ 63%]
........................................................................ [ 66%]
........................................................................ [ 69%]
........................................................................ [ 72%]
........................................................................ [ 75%]
........................................................................ [ 78%]
........................................................................ [ 81%]
........................................................................ [ 85%]
........................................................................ [ 88%]
........................................................................ [ 91%]
........................................................................ [ 94%]
........................................................................ [ 97%]
.....................................................                    [100%]
=================================== FAILURES ===================================
_____________ test_backend_test_count_in_readme_matches_collection _____________

    def test_backend_test_count_in_readme_matches_collection():
>       assert claims.backend_test_count_errors() == []
E       AssertionError: assert ['README.md:1...ory has 2285'] == []
E         
E         Left contains 3 more items, first extra item: 'README.md:14 states 2284 backend tests; the repository has 2285'
E         Use -v to get more diff

backend/tests/test_readme_claims.py:9: AssertionError
=============================== warnings summary ===============================
../../../../../../../..<scratch-venv>/lib/python3.14/site-packages/starlette/testclient.py:53
  <scratch-venv>/lib/python3.14/site-packages/starlette/testclient.py:53: DeprecationWarning: The anyio.abc.BlockingPortal alias is deprecated, use anyio.from_thread.BlockingPortal instead.
    _PortalFactoryType = Callable[[], AbstractContextManager[anyio.abc.BlockingPortal]]

backend/tests/test_kb_search.py::test_real_vector_backend_global_ordinals_and_cleanup[faiss]
  <frozen importlib._bootstrap>:491: DeprecationWarning: builtin type SwigPyPacked has no __module__ attribute

backend/tests/test_kb_search.py::test_real_vector_backend_global_ordinals_and_cleanup[faiss]
  <frozen importlib._bootstrap>:491: DeprecationWarning: builtin type SwigPyObject has no __module__ attribute

backend/tests/test_kb_search.py::test_real_vector_backend_global_ordinals_and_cleanup[faiss]
  <frozen importlib._bootstrap>:491: DeprecationWarning: builtin type swigvarlink has no __module__ attribute

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== short test summary info ============================
FAILED backend/tests/test_readme_claims.py::test_backend_test_count_in_readme_matches_collection
1 failed, 2274 passed, 3 skipped, 7 xfailed, 4 warnings in 140.73s (0:02:20)
exit 1 (144 s)
