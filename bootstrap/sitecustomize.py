"""Kodaq: carrega as bibliotecas nativas que os wheels Android instalam em site-packages/opt/lib."""
def _kodaq_libs():
    import ctypes, glob, os, sys
    pending = [f for p in sys.path if p.endswith('site-packages')
               for f in glob.glob(os.path.join(p, 'opt', 'lib', '*.so*'))]
    # Repete enquanto houver progresso: uma biblioteca pode depender de outra.
    while pending:
        failed = []
        for f in pending:
            try:
                ctypes.CDLL(f, mode=ctypes.RTLD_GLOBAL)
            except OSError:
                failed.append(f)
        if len(failed) == len(pending):
            break
        pending = failed
try:
    _kodaq_libs()
except Exception:
    pass
del _kodaq_libs
