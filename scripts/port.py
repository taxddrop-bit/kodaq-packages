#!/usr/bin/env python3
"""Cria a receita de um port a partir de um repositório: python3 scripts/port.py dono/repo [nome] [deps...]"""
import json,re,subprocess,sys
from pathlib import Path
if len(sys.argv)<2:sys.exit(__doc__)
slug=sys.argv[1];name=(sys.argv[2] if len(sys.argv)>2 else slug.split('/')[1]).lower()
api=lambda p:json.loads(subprocess.check_output(['gh','api',p]))
tags=[t['name'] for t in api(f'repos/{slug}/tags?per_page=100')]
stable=[t for t in tags if re.fullmatch(r'[A-Za-z_-]*\d+([._]\d+)*',t)]
if not stable:sys.exit('Sem tag estável')
tag=max(stable,key=lambda t:tuple(map(int,re.findall(r'\d+',t))))
files={f['name'] for f in api(f'repos/{slug}/contents?ref={tag}')}
if 'CMakeLists.txt' in files:kind='cmake'
elif 'configure' in files:kind='autotools'
else:sys.exit('Sem CMakeLists.txt nem configure: escreva a receita com "url" de um tarball de release')
path=Path('recipes/arm64.json');recipes=json.loads(path.read_text())
if name in recipes:sys.exit('Receita já existe: '+name)
recipes[name]=dict(repo=slug,pattern=re.sub(r'\d+','[0-9]+',re.escape(tag)),builder=kind,optional=True,deps=sys.argv[3:])
path.write_text('{\n'+',\n'.join(f'  {json.dumps(k)}:{json.dumps(v,separators=(",",":"))}' for k,v in recipes.items())+'\n}\n')
print(f'Port {name} ({kind}, {tag}) adicionado. Faça commit e push para o GitHub compilar.')
