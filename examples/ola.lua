local nome = arg[1] or "Kodaq"
print(("Olá, %s!"):format(nome))
print("Interpretador: " .. _VERSION)
print("Pasta pessoal: " .. (os.getenv("HOME") or ""))
