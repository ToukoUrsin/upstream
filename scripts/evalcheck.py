"""The plain rule both accuracy checks use: the right number appears, a distinctive word of each right name appears,
or the reply starts with the right yes or no."""
import re

WORDS = {w: i for i, w in enumerate('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split())}
def check(x, a):
    t = (a or '').lower()
    if not t or t.startswith('error'): return False
    if isinstance(x['truth'], int):
        nums = {int(n.replace(',', '')) for n in re.findall(r'\d[\d,]*', t)} | {WORDS[w] for w in re.findall(r'[a-z]+', t) if w in WORDS}
        return x['truth'] in nums
    if x['truth'] in ('yes', 'no'):
        first = re.match(r'\W*(yes|no)\b', t)
        return bool(first) and first.group(1) == x['truth']
    if x.get('truth_all'): return all(any(w in t for w in ws) for ws in x['truth_all'])
    return any(w in t for w in x['truth_tokens'])
