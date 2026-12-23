import resource, runpy, sys
from pathlib import Path
import backend.app.pdf_extract as m
real = m.extract
def spy(p): print('during extraction: RLIMIT_CPU', resource.getrlimit(resource.RLIMIT_CPU), 'RLIMIT_AS', resource.getrlimit(resource.RLIMIT_AS), 'infinity is', resource.RLIM_INFINITY); return real(p)
m.extract = spy
runpy.run_module('backend.app.vector_extract', run_name='__main__')
