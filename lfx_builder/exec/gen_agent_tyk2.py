#!/usr/bin/env python3
"""Собирает с нуля: ChatInput -> Agent -> ChatOutput, TykVLLMModel ->(model) Agent."""
import copy
import json

def h(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False).replace('"', 'œ')

allc = json.load(open('/tmp/all.json'))
flow_doc = json.load(open('/tmp/simple_agent.json'))
src = flow_doc['data']
tyk_def = allc['custom_components']['TykVLLMModel']

def donor(t):
    return next(n for n in src['nodes'] if n['data'].get('type') == t)

ci = donor('ChatInput'); co = donor('ChatOutput'); ag = donor('Agent')
ag_id = ag['id']
TYK_ID = 'TykVLLMModel-agent2'

tyk_node = {
    'id': TYK_ID, 'type': 'TykVLLMModel',
    'position': {'x': float(ag['position']['x']) - 420, 'y': float(ag['position']['y']) - 260},
    'positionAbsolute': {'x': float(ag['position']['x']) - 420, 'y': float(ag['position']['y']) - 260},
    'data': {'id': TYK_ID, 'type': 'TykVLLMModel', 'selected': False,
             'node': copy.deepcopy(tyk_def), 'template': copy.deepcopy(tyk_def['template'])},
}
tpl = tyk_node['data']['template']
tpl['model_name']['value'] = 'qwen3.5-27b-q8-mtp-vision'
if 'reasoning_mode' in tpl:
    tpl['reasoning_mode']['value'] = 'off'

# сброс provider-выбора в Agent.model
for holder in (ag['data']['node']['template'], ag['data'].get('template', {})):
    m = holder.get('model')
    if isinstance(m, dict):
        m['value'] = ''
        m['real_value'] = None

def edge(sid, s_type, s_name, s_types, tid, t_field, t_types, t_type):
    sh = {'dataType': s_type, 'id': sid, 'name': s_name, 'output_types': s_types}
    th = {'fieldName': t_field, 'id': tid, 'inputTypes': t_types, 'type': t_type}
    return {'id': f'reactflow__edge-{sid}{s_name}-{tid}{t_field}', 'source': sid, 'target': tid,
            'sourceHandle': h(sh), 'targetHandle': h(th), 'type': 'custom', 'animated': False,
            'data': {'sourceHandle': sh, 'targetHandle': th}}

edges = [
    edge(ci['id'], 'ChatInput', 'message', ['Message'], ag_id, 'input_value', ['Message'], 'str'),
    edge(ag_id, 'Agent', 'response', ['Message'], co['id'], 'input_value',
         ['Data', 'JSON', 'DataFrame', 'Table', 'Message'], 'other'),
    edge(TYK_ID, 'TykVLLMModel', 'model_output', ['LanguageModel'], ag_id, 'model', ['LanguageModel'], 'LanguageModel'),
]
out = {
    'name': 'Agent + Tyk (connected) v2',
    'description': '', 'is_component': False, 'data': {'nodes': [ci, ag, co, tyk_node], 'edges': edges,
                 'viewport': src.get('viewport', {'x': 0, 'y': 0, 'zoom': 0.7})},
}
json.dump(out, open('/tmp/agent_tyk_flow2.json', 'w'), ensure_ascii=False)
print('ok: nodes 4, edges 3')
