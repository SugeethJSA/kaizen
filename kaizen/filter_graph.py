"""Structured filter graph validation and shell-free argument compilation."""
from dataclasses import dataclass,field
import re

@dataclass
class FilterNode:
    name: str
    inputs: list[str]
    outputs: list[str]
    parameters: dict[str,str] = field(default_factory=dict)


def escape_value(value):
    value=str(value)
    if '\0' in value: raise ValueError('Null characters are not allowed')
    for char in ('\\',"'",':'): value=value.replace(char,'\\'+char)
    for char in ('\\',"'",'[',']',',',';'): value=value.replace(char,'\\'+char)
    return value


def compile_graph(nodes,input_count):
    if not nodes: raise ValueError('Add at least one filter node')
    produced={}; consumed={}
    for index,node in enumerate(nodes):
        if not re.fullmatch(r'[A-Za-z0-9_]+',node.name): raise ValueError('Invalid filter name')
        for label in node.outputs:
            if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',label): raise ValueError('Output labels must be names such as scaled or audio_out')
            if label in produced: raise ValueError('Duplicate output label: '+label)
            produced[label]=index
    dependencies={index:set() for index in range(len(nodes))}
    for index,node in enumerate(nodes):
        for label in node.inputs:
            if label in produced:
                dependencies[index].add(produced[label]); consumed[label]=consumed.get(label,0)+1
                if consumed[label]>1: raise ValueError('A filter output is used twice; insert split/asplit first: '+label)
            else:
                match=re.fullmatch(r'(\d+):[vas](?::\d+)?',label)
                if not match or int(match[1])>=input_count: raise ValueError('Unknown input link: '+label)
    ordered=[]; pending=set(dependencies)
    while pending:
        ready=[i for i in sorted(pending) if dependencies[i].issubset(ordered)]
        if not ready: raise ValueError('Filter graph contains a cycle')
        ordered.extend(ready); pending.difference_update(ready)
    parts=[]
    for index in ordered:
        node=nodes[index]; params=[]
        for name,value in node.parameters.items():
            if not re.fullmatch(r'[A-Za-z0-9_]+',name): raise ValueError('Invalid filter parameter name')
            params.append(name+'='+escape_value(value))
        parts.append(''.join('['+link+']' for link in node.inputs)+node.name+('='+':'.join(params) if params else '')+''.join('['+link+']' for link in node.outputs))
    return ';'.join(parts),[label for label in produced if label not in consumed]


def graph_job(inputs,outputs,nodes):
    graph,terminal=compile_graph(nodes,len(inputs))
    if not inputs or not outputs: raise ValueError('Add input and output locations')
    args=['-hide_banner']
    for source in inputs:
        if not source.strip(): raise ValueError('Input location is empty')
        args+=['-i',source]
    args+=['-filter_complex',graph]
    mapped=[]
    for path,mappings,video_codec,audio_codec in outputs:
        if not path.strip() or not mappings: raise ValueError('Output needs a path and stream mappings')
        for mapping in mappings:
            if mapping in terminal:
                args+=['-map','['+mapping+']']; mapped.append(mapping)
            elif re.fullmatch(r'\d+:[vas](?::\d+)?\??',mapping):
                if int(mapping.split(':')[0])>=len(inputs): raise ValueError('Mapped input does not exist')
                args+=['-map',mapping]
            else: raise ValueError('Unknown output mapping: '+mapping)
        if video_codec: args+=['-c:v',video_codec]
        if audio_codec: args+=['-c:a',audio_codec]
        args+=[path]
    if sorted(mapped)!=sorted(terminal): raise ValueError('Map each terminal filter output exactly once; use split/asplit for multiple outputs')
    return args
