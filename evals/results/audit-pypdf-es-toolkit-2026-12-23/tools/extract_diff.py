"""Per-page differences between two extract_compare.py outputs (token level: words and whitespace runs)."""
import collections, difflib, json, re, sys
a, b = (json.load(open(p)) for p in sys.argv[1:3])
for name in a['files']:
    x, y = a['files'][name]['pages'], b['files'][name]['pages']
    changed = [i for i, (p, q) in enumerate(zip(x, y), 1) if p != q]
    glued = [i for i in changed if ''.join(x[i-1].split()) != ''.join(y[i-1].split())]
    bag = [i for i in glued if sorted(''.join(x[i-1].split())) != sorted(''.join(y[i-1].split()))]
    print(f"== {name}: {a['pypdf']} -> {b['pypdf']}; pages {len(x)}/{len(y)}; changed {len(changed)}; "
          f"non-whitespace text differs on {len(glued)}; same characters in another order on {len(glued)-len(bag)}")
    print('   seconds', a['files'][name]['seconds'], '->', b['files'][name]['seconds'])
    print('   changed pages', changed); print('   non-whitespace change', glued, 'characters differ', bag)
    kinds = collections.Counter(); samples = []
    for i in changed:
        p, q = (re.findall(r'\s+|\S+', t) for t in (x[i-1], y[i-1]))
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, p, q).get_opcodes():
            if tag != 'equal':
                old, new = ''.join(p[i1:i2]), ''.join(q[j1:j2])
                kinds[(old[:60], new[:60])] += 1
                if len(samples) < 25: samples.append((i, ''.join(p[max(0,i1-4):i2+4])[:140], ''.join(q[max(0,j1-4):j2+4])[:140]))
    for (old, new), n in kinds.most_common(20): print('  ', n, repr(old), '->', repr(new))
    print('   total edits', sum(kinds.values()))
    for s in samples: print('   p', s[0], repr(s[1]), '=>', repr(s[2]))
