import re, sys, collections, json
sys.path.insert(0, '.')
from gitdata import annual_paths, batch_read
from annualxml import parse_annual
sys.stdout.reconfigure(encoding='utf-8')
paths = [p for p in annual_paths() if re.search(r'/(201[2-9]|202\d)/', p)]
data = batch_read(paths)
RULE = re.compile(r'appl(?:y|ies)|come(?:s)? into force|came into force|deemed to have come into force', re.I)
rules = []
acts = collections.Counter()
for p, b in data.items():
    try:
        st = parse_annual(b)
    except Exception as e:
        print('PARSE FAIL', p, e); continue
    for sec in st['sections']:
        acts[sec['act']] += 1
        if sec['act'] != 'Income Tax Act':
            continue
        for sub in sec['subsections']:
            if sub['type'] != 'amending' and RULE.search(sub['text']):
                rules.append({'file': p.rsplit('/',1)[-1], 'sec': sec['num'], 'sub': sub['label'], 'type': sub['type'], 'text': sub['text']})
print('acts top', acts.most_common(8))
print('ITA rule subsections', len(rules))
def shape(t):
    t = re.sub(r'(January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}', '<DATE>', t)
    t = re.sub(r'\b(19|20)\d\d\b', '<YEAR>', t)
    t = re.sub(r'^(Subsections?|Paragraphs?|Sections?|Subparagraphs?) [^a-z]*?(?= (apply|applies|come|comes|is|are) )', r'<SUBS>', t)
    return t[:110]
cnt = collections.Counter(shape(r['text']) for r in rules)
for k, v in cnt.most_common(45):
    print(f'{v:5d}  {k}')
json.dump(rules, open('survey_rules.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
