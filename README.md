# Kodaq Packages

Bibliotecas estáticas ARM64 para o editor Android Kodaq. Os pacotes incluem cabeçalhos, arquivos .a e licenças. O formato é próprio do Kodaq. O prefixo vem de filesDir do aplicativo dev.kodaq.

## Uso no terminal Kodaq

~~~sh
pkg update
pkg list
pkg install libpng lua
pkg installed
pkg upgrade
~~~

A instalação de libpng inclui zlib. Outras receitas disponíveis são LZ4 e Zstandard. O comando apt no Kodaq é um atalho para esse cliente, sem compatibilidade com repositórios Debian. O cliente não roda scripts de instalação. O interpretador Lua é um executável separado entregue no APK.

No terminal do Kodaq, `kodaq install python lua` instala os interpretadores. `pkg` e `apt` são atalhos.

Para portar um projeto CMake ou configure: `python3 scripts/port.py dono/repo`, depois commit e push.

## Pacotes prontos (clang, cmake, make, ninja, git, Node.js, ffmpeg)

~~~sh
pkg update
pkg install kodaq-cli    # só na primeira vez, depois reabra o app
pkg install clang make cmake ninja pkg-config git nodejs-lts npm
~~~

Cada arquivo termux/NOME.yml pede um pacote do repositório oficial do Termux e define o teste dele. scripts/termux.py baixa as dependências, confere o SHA-256 e troca o caminho para o do Kodaq. Para adicionar uma biblioteca, crie um novo .yml. A verificação é diária e nada é publicado se algum teste falhar.

## Arquivos

- recipes/arm64.json especifica origem, padrão de versão, arquivos, licenças e dependências em ordem de construção.
- scripts/versions.py resolve tags estáveis para commits e calcula uma impressão digital. A compilação é pulada se a última publicação já contém essa impressão.
- scripts/build.py baixa os fontes por commit, compila para AArch64 e monta os ZIPs e index.json. scripts/smoke.c confere a ligação conjunta de todas as bibliotecas.
- .github/workflows/libraries.yml contém a definição do GitHub Actions. O agendamento diário é às 06h UTC, com execução manual adicional. A execução requer o segredo KODAQ_INDEX_RSA. A chave pública correspondente está em catalog.der no formato SPKI.
- O build usa o NDK no runner Ubuntu com API 26. A execução local no Termux ARM64 usa clang e llvm-ar. Com Python 3, GitHub CLI autenticado e curl, execute os comandos abaixo.

~~~sh
python3 scripts/versions.py
python3 scripts/build.py
~~~

## Publicação

O job de compilação tem leitura do repositório. Outro job recebe os artefatos, assina o índice com RSA e SHA-256 e publica no GitHub Releases. Cada entrada contém o commit de origem, a versão, as dependências e o SHA-256 do ZIP. Alterações upstream são compiladas automaticamente por tag. A assinatura atesta a origem do catálogo, sem auditoria de cada nova versão upstream. O aplicativo só instala atualizações solicitadas no terminal.

Os pacotes são distribuídos com as respectivas licenças em share/licenses. Não publique arquivos de chave privada neste repositório.

## Executar código pelo terminal do editor

O arquivo de exemplo é opcional. Escolha uma pasta local vazia e confira o conteúdo antes de executar.

~~~sh
kodaq-get https://raw.githubusercontent.com/taxddrop-bit/kodaq-packages/main/examples/ola.lua ola.lua
cat ola.lua
lua ola.lua Kodaq
~~~

O comando de download exige HTTPS e recusa sobrescrever um arquivo existente. O cliente de pacotes valida o índice assinado. Downloads manuais de outras URLs não têm essa assinatura.
