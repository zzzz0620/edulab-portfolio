"""Export only reviewed teaching content; never read learner records or API keys."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'apps/k12'))
from core.knowledge import k12_ai_knowledge as kb

STAGES = {
    'L1': {'name': '小学低年级', 'grades': '1–3 年级'},
    'L2': {'name': '小学高年级', 'grades': '4–6 年级'},
    'L3': {'name': '初中', 'grades': '7–9 年级'},
    'L4': {'name': '高中', 'grades': '10–12 年级'},
}
modules = []
for m in kb.list_modules():
    stages = {}
    for stage in STAGES:
        c = kb.get_stage_content(m['module_id'], stage)
        q = c['quiz']
        assert isinstance(q['answer'], int) and 0 <= q['answer'] < len(q['options'])
        stages[stage] = {'explanation': c['讲解'], 'quiz': {k: q.get(k, '') for k in ('question', 'options', 'answer', 'hint')}}
    modules.append({'id': m['module_id'], 'title': m['title'], 'summary': m['summary'], 'points': m.get('points', []), 'stages': stages})
output = ROOT / 'site/assets/learning-data.js'
output.write_text('// Generated from apps/k12/core/knowledge/k12_ai_knowledge.py\nwindow.LEARNING_DATA = ' + json.dumps({'stages': STAGES, 'modules': modules}, ensure_ascii=False, indent=2) + ';\n', encoding='utf-8')
print(f'Exported {len(modules)} modules × {len(STAGES)} stages to {output.relative_to(ROOT)}')
