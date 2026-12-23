"""Lê pacotes/*.yml (um por biblioteca) e ordena pelas dependências de compilação."""
from pathlib import Path
import yaml
def load():
    specs={s['name']:s for s in (yaml.safe_load(f.read_text()) for f in sorted(Path('pacotes').glob('*.yml')))}
    out={}
    def visit(n):
        if n in out:return
        for d in specs[n].get('needs',[]):visit(d)
        out[n]=specs[n]
    for n in specs:visit(n)
    return out
