"""One controlled interleaving. An unrelated thread allocates during the measured action."""
from pathlib import Path
import sys,tempfile,threading,tracemalloc
sys.path.insert(0,str(Path('head').resolve()))
from backend.tests import test_pdf_extract as t
import pypdf
print('pypdf',pypdf.__version__)
def measure(size):
    go=threading.Event()
    ready=threading.Event()
    done=threading.Event()
    def unrelated():
        go.wait()
        buffer=bytearray(size)
        ready.set()
        done.wait()
        assert len(buffer)==size
    thread=threading.Thread(target=unrelated)
    thread.start()
    def extract(path):
        if tracemalloc.is_tracing():
            go.set()
            assert ready.wait(5)
        return real(path)
    real=t.extract
    t.extract=extract
    try:
        case=t.test_decoded_page_content_is_not_kept_after_its_page
        with tempfile.TemporaryDirectory() as folder:
            case(Path(folder))
        print('unrelated bytes',size,'PASS')
        assert size==0
    except AssertionError as exc:
        assert 'times the content of all pages' in str(exc) and size
        print('unrelated bytes',size,'FAIL',str(exc))
    finally:
        go.set()
        done.set()
        thread.join(5)
        t.extract=real
measure(0)
measure(8_000_000)
measure(0)
tracemalloc.start()
print('tracing before helper',tracemalloc.is_tracing())
t.peak_memory(lambda: None)
print('tracing after helper',tracemalloc.is_tracing())
